"""The GitHub sign-in, the Git feature's (rules in domain/sync.py): the one every GitHub call of Releases uses
(services/releases.py), the links a connected project keeps (sync.json), and the user's repositories. A team
held in a GitHub repository went (the owner, 2026-11-29: "Remove it"): a team is a team folder on a file share,
and Git is Releases only, so nothing here clones, pulls or pushes a folder any more. Through GitHub's web API: no
Git on this computer.

  sign-in       Sign in with GitHub (the device flow, when the app has its client id) or Use a token (a
                fine-grained personal access token pasted once). The token is the keyring's only: never in a file,
                an answer, a log or context.md. The user's own (403 for the agent), and Sign out
  status        signed in or not (the login), whether Sign in with GitHub works, the token's steps
  repositories  the signed-in user's repositories (Releases' Connect)
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any, Protocol

from swissarmybench.services.ports import Approvals
from swissarmybench.services.workspace import Conflict, NotFound, Refused, Workspace
from swissarmybench_git.domain import sync as rules


class Client(Protocol):
    """adapters/github_sync.py GitHubClient."""

    def user(self) -> dict[str, Any]: ...

    def repositories(self) -> list[dict[str, Any]]: ...

    def default_branch(self, repository: str) -> str: ...

    def organisations(self) -> list[str]: ...

    def create_repository(self, owner: str | None, name: str, private: bool = True) -> dict[str, Any]: ...

    def head(self, repository: str, branch: str) -> str | None: ...

    def tree_of(self, repository: str, commit: str) -> str: ...

    def tree(self, repository: str, tree: str) -> dict[str, tuple[str, int, str]]: ...

    def blob(self, repository: str, sha: str) -> bytes: ...

    def behind(self, repository: str, base: str, head: str) -> int: ...

    def create_blob(self, repository: str, data: bytes) -> str: ...

    def create_tree(self, repository: str, base_tree: str | None, entries: list[dict[str, Any]]) -> str: ...

    def create_commit(self, repository: str, words: str, tree: str, parent: str) -> str: ...

    def move_ref(self, repository: str, branch: str, commit: str) -> None: ...

    def tags(self, repository: str) -> dict[str, str]: ...

    def releases(self, repository: str, etag: list[str] | None = None) -> list[dict[str, Any]] | None: ...

    def create_tag(self, repository: str, tag: str, commit: str) -> None: ...

    def create_release(self, repository: str, tag: str, name: str, notes: str) -> str: ...

    def device_code(self, client_id: str) -> dict[str, Any]: ...

    def device_token(self, client_id: str, device_code: str) -> dict[str, Any]: ...


class Token(Protocol):
    def get(self) -> str | None: ...

    def set(self, token: str) -> None: ...

    def delete(self) -> None: ...


class Links(Protocol):
    def read(self) -> dict[str, Any]: ...

    def write(self, data: dict[str, Any]) -> None: ...


class Folder(Protocol):
    def full(self, folder: str) -> object:
        """The folder's real path (its words: str(...))."""
        ...

    def inside(self, folder: str, top: str) -> str | None:
        """Where `folder` is inside `top`, as a slash path ("" when it is `top`); None when it is not."""
        ...

    def child(self, folder: str, name: str) -> str: ...

    def make(self, folder: str) -> None: ...

    def ignore(self, folder: str, also: tuple[rules.Rule, ...] = ()) -> rules.Ignore: ...

    def files(self, folder: str, also: tuple[rules.Rule, ...] = ()) -> tuple[dict[str, str], list[str]]: ...

    def read(self, folder: str, rel: str) -> bytes: ...

    def exists(self, folder: str, rel: str) -> bool: ...

    def write(self, folder: str, rel: str, data: bytes) -> None: ...

    def remove(self, folder: str, rel: str) -> None: ...

    def is_empty(self, folder: str) -> bool: ...

    def is_folder(self, folder: str) -> bool: ...


class GitHubSync:
    def __init__(
        self,
        ws: Workspace,
        client: Callable[[str | None], Client],
        token: Token,
        links: Links,
        folder: Folder,
        approvals: Approvals,
        client_id: str = "",
        known_secrets: Callable[[], list[str]] = list,
        project: Callable[[], str | None] = lambda: None,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ws = ws
        self._client = client
        self._token = token
        self._links = links
        self._files = folder
        self._approvals = approvals
        self._client_id = client_id.strip()
        self._known = known_secrets
        self._project = project  # the open project's folder
        self._now = now
        self._lock = asyncio.Lock()
        self._device: dict[str, Any] | None = None

    # ===== who is signed in =====

    def _signed_in(self) -> str:
        token = self._token.get()
        if not token:
            raise Refused("Sign in to GitHub first: the Releases page.")
        return token

    def _account(self) -> str | None:
        found = self._links.read().get("account")
        return str(found) if found else None

    def _set_account(self, login: str | None) -> None:
        data = self._links.read()
        data["account"] = login
        self._links.write(data)

    async def _changed(self) -> None:
        await self.ws.live.broadcast({"type": "sync_changed"})

    @staticmethod
    def _user_only(who: str, doing: str) -> None:
        if who == "agent":
            raise Refused(f"{doing} is the user's own: on the Releases page.")

    async def sign_in_token(self, body: Any, who: str = "user") -> dict[str, Any]:
        """Use a token: {"token"}: checked with GitHub (who it signs in), then kept in the keyring only."""
        self._user_only(who, "Signing in to GitHub")
        token = str(body.get("token") or "").strip() if isinstance(body, dict) else ""
        if not token or len(token) > 400 or any(c.isspace() for c in token):
            raise rules.SyncError("Paste the token GitHub made (one line).")
        login = await self._login(token)
        self._token.set(token)
        self._set_account(login)
        self.ws.audit.write(who, "github_sign_in", None, how="token")
        await self._changed()
        return {"signed_in": True, "account": login}

    async def _login(self, token: str) -> str:
        try:
            found = await asyncio.to_thread(lambda: self._client(token).user())
        except Exception as error:
            if getattr(error, "status", None) == 401:
                raise rules.SyncError(
                    "GitHub refused that token: make a new one and paste it again."
                ) from None
            raise rules.SyncError(str(error)) from None
        login = str(found.get("login") or "")
        if not login:
            raise rules.SyncError("GitHub did not say who the token signs in.")
        return login

    async def device_start(self, who: str = "user") -> dict[str, Any]:
        """Sign in with GitHub: the device flow's code to type at github.com/login/device."""
        self._user_only(who, "Signing in to GitHub")
        if not self._client_id:
            raise rules.SyncError(
                "Sign in with GitHub needs the app's registration with GitHub, which this build does not have "
                "yet: use a token instead."
            )
        try:
            found = await asyncio.to_thread(lambda: self._client(None).device_code(self._client_id))
        except Exception as error:
            raise rules.SyncError(str(error)) from None
        self._device = {
            "code": str(found["device_code"]),
            "until": self._now() + float(found.get("expires_in") or 900),
        }
        return {
            "user_code": str(found.get("user_code") or ""),
            "verification_uri": str(found.get("verification_uri") or "https://github.com/login/device"),
            "interval": int(found.get("interval") or 5),
            "expires_in": int(found.get("expires_in") or 900),
        }

    async def device_poll(self, who: str = "user") -> dict[str, Any]:
        """Has the user typed the code? {"state": "pending" (and the seconds to wait), "signed_in",
        "expired", "denied"}."""
        self._user_only(who, "Signing in to GitHub")
        held = self._device
        if held is None:
            raise rules.SyncError("Start Sign in with GitHub first.")
        if self._now() > float(held["until"]):
            self._device = None
            return {"state": "expired", "words": "The code ran out: start again."}
        try:
            found = await asyncio.to_thread(
                lambda: self._client(None).device_token(self._client_id, held["code"])
            )
        except Exception as error:
            raise rules.SyncError(str(error)) from None
        state, value = rules.device_answer(found)
        if state == "pending":
            return {"state": "pending", "interval": value}
        self._device = None
        if state == "token":
            login = await self._login(str(value))
            self._token.set(str(value))
            self._set_account(login)
            self.ws.audit.write(who, "github_sign_in", None, how="device")
            await self._changed()
            return {"state": "signed_in", "account": login}
        words = {
            "expired": "The code ran out: start again.",
            "denied": "The sign-in was cancelled on GitHub.",
        }.get(state, str(value))
        return {"state": state if state in ("expired", "denied") else "error", "words": words}

    async def sign_out(self, who: str = "user") -> dict[str, Any]:
        self._user_only(who, "Signing out of GitHub")
        self._token.delete()
        self._set_account(None)
        self._device = None
        self.ws.audit.write(who, "github_sign_out", None)
        await self._changed()
        return {"signed_in": False}

    async def repositories(self, who: str = "user") -> dict[str, Any]:
        """The signed-in user's repositories (Clone a repository's list)."""
        token = self._signed_in()
        try:
            found = await asyncio.to_thread(lambda: self._client(token).repositories())
        except Exception as error:
            raise rules.SyncError(str(error)) from None
        return {"repositories": found, "account": self._account()}

    # ===== the links =====

    def _link(self, folder: str) -> rules.Link | None:
        return rules.Link.from_json(self._links.read()["folders"].get(folder))

    def _save(self, folder: str, link: rules.Link | None) -> None:
        data = self._links.read()
        if link is None:
            data["folders"].pop(folder, None)
        else:
            data["folders"][folder] = link.to_json()
        self._links.write(data)

    # ===== status =====

    async def status(self, who: str = "user") -> dict[str, Any]:
        """Signed in or not (the login, never the token), whether Sign in with GitHub works, the token's steps."""
        token = self._token.get()
        return {
            "signed_in": bool(token),
            "account": self._account() if token else None,
            "device": bool(self._client_id),
            "token_steps": list(rules.TOKEN_STEPS),
        }


def _sync(run: Callable[[], Any]) -> Any:
    """A GitHub call: its plain words as a SyncError (409 stays a Conflict, 404 a NotFound)."""
    try:
        return run()
    except (Conflict, NotFound, Refused, rules.SyncError):
        raise
    except Exception as error:
        status = getattr(error, "status", None)
        if status == 404:
            raise NotFound(str(error)) from None
        if status in (409, 422):
            raise Conflict(str(error)) from None
        if status == 401:
            raise Refused(str(error)) from None
        raise rules.SyncError(str(error)) from None
