"""The Git feature's GitHub sign-in over HTTP, against a GitHub stood in for on 127.0.0.1
(tests/github_standin.py; real GitHub is never reached): signing in (a token, the device flow; the token in the
keyring only and never in an answer, a file or a log), the repositories, and a team held in a GitHub repository
gone (the owner, 2026-11-29: "Remove it"). The Releases page is tests/test_releases.py's. Made-up data only."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from swissarmybench_git import extension as git_extension
from tests.conftest import AGENT, AUTH, make_client
from tests.fake_keyring import MemoryKeyring, memory_keyring
from tests.github_standin import LOGIN, TOKEN, GitHubStandin

REPO = "made-up-team/meta-store"
SHARED = "made-up-team/shared-projects"
CONNECTION = (
    b'# /// swissarmybench-blade\n# format = 1\n# name = "Warehouse"\n# kind = "sql"\n# template = "sqlite"\n'
    b'# dialect = "sqlite"\n# ///\nimport sqlite3\nconn = sqlite3.connect(":memory:")\n'
)


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> Iterator[GitHubStandin]:
    with GitHubStandin() as standin:
        monkeypatch.setenv("SWISSARMYBENCH_GITHUB_API", standin.url)
        monkeypatch.setenv("SWISSARMYBENCH_GITHUB_WEB", standin.url)
        monkeypatch.delenv("SWISSARMYBENCH_GITHUB_CLIENT_ID", raising=False)
        # A token only, unless a test names a client id (the real one is the owner's registered app's).
        monkeypatch.setattr(git_extension, "CLIENT_ID", "")
        yield standin


@pytest.fixture
def vault() -> Iterator[MemoryKeyring]:
    with memory_keyring() as fake:
        yield fake


def ok(response: Any) -> Any:
    assert response.status_code == 200, response.text
    return response.json()


def answer(client: TestClient, approve: bool) -> threading.Thread:
    def run() -> None:
        for _ in range(200):
            pending = client.get("/agent/approvals", headers=AUTH).json()["pending"]
            if pending:
                client.post(f"/agent/approvals/{pending[0]['id']}", json={"approve": approve}, headers=AUTH)
                return
            time.sleep(0.05)

    thread = threading.Thread(target=run)
    thread.start()
    return thread


def signed_in(client: TestClient) -> None:
    ok(client.post("/git/sign-in/token", json={"token": TOKEN}, headers=AUTH))


def every_text(tmp_path: Path) -> bytes:
    found = b""
    for path in (tmp_path / "state").rglob("*"):
        if path.is_file():
            found += path.read_bytes()
    return found


def test_signing_in_keeps_the_token_in_the_keyring_only(
    tmp_path: Path, hub: GitHubStandin, vault: MemoryKeyring
) -> None:
    with make_client(tmp_path) as client:
        status = ok(client.get("/git", headers=AUTH))
        assert status["signed_in"] is False and status["device"] is False
        assert "Fine-grained tokens" in " ".join(status["token_steps"])
        # The agent never signs in, nor out.
        assert client.post("/git/sign-in/token", json={"token": TOKEN}, headers=AGENT).status_code == 403
        assert client.post("/git/sign-in/device", headers=AGENT).status_code == 403
        # A token GitHub refuses.
        refused = client.post("/git/sign-in/token", json={"token": "github_pat_made_up_wrong"}, headers=AUTH)
        assert refused.status_code == 400 and "GitHub refused that token" in refused.text
        # No client id: Sign in with GitHub says so.
        device = client.post("/git/sign-in/device", headers=AUTH)
        assert device.status_code == 400 and "use a token instead" in device.text
        done = ok(client.post("/git/sign-in/token", json={"token": TOKEN}, headers=AUTH))
        assert done == {"signed_in": True, "account": LOGIN}
        assert vault.values[("SwissArmyBench", "github/token")] == TOKEN
        answers = [
            client.get("/git", headers=AGENT).text,
            client.get("/git/repositories", headers=AGENT).text,
        ]
        assert all(TOKEN not in a for a in answers) and REPO not in answers[1]
        hub.repository(REPO, {"README.md": b"# Meta store\n"})
        assert ok(client.get("/git/repositories", headers=AGENT))["repositories"][0]["repository"] == REPO
        assert client.post("/git/sign-out", headers=AGENT).status_code == 403
        ok(client.post("/git/sign-out", headers=AUTH))
        assert ("SwissArmyBench", "github/token") not in vault.values
        assert client.get("/git/repositories", headers=AUTH).status_code == 403
    assert TOKEN.encode() not in every_text(tmp_path)


def test_the_device_flow(
    tmp_path: Path, hub: GitHubStandin, vault: MemoryKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SWISSARMYBENCH_GITHUB_CLIENT_ID", "made-up-client-id")
    with make_client(tmp_path) as client:
        assert ok(client.get("/git", headers=AUTH))["device"] is True
        assert client.post("/git/sign-in/device/poll", headers=AUTH).status_code == 400  # not started
        started = ok(client.post("/git/sign-in/device", headers=AUTH))
        assert (
            started["user_code"] == "WDJB-MJHT"
            and started["verification_uri"] == "https://github.com/login/device"
        )
        assert "device_code" not in started
        assert ok(client.post("/git/sign-in/device/poll", headers=AUTH))["state"] == "pending"
        hub.device_ready = True
        assert ok(client.post("/git/sign-in/device/poll", headers=AUTH)) == {
            "state": "signed_in",
            "account": LOGIN,
        }
        assert vault.values[("SwissArmyBench", "github/token")] == TOKEN
    assert TOKEN.encode() not in every_text(tmp_path)


def test_a_team_held_in_github_went(tmp_path: Path, hub: GitHubStandin, vault: MemoryKeyring) -> None:
    """The owner, 2026-11-29: "Remove it": GitHub is Releases' only; the old sync routes are gone and the old
    commands answer in one sentence for one release."""
    from swissarmybench.cli import commands
    from swissarmybench.cli.api import CommandError

    with make_client(tmp_path) as client:
        signed_in(client)
        for route in ("/git/pull", "/git/push"):
            assert client.post(route, json={"which": "library"}, headers=AUTH).status_code in (404, 405)
        status = ok(client.get("/git", headers=AUTH))
        assert set(status) == {"signed_in", "account", "device", "token_steps"}
    for name in ("github_pull", "github_push"):
        with pytest.raises(CommandError, match="team folder on a file share"):
            commands.execute(name, {})


def test_githubs_sign_in_refusals_are_said_in_plain_words() -> None:
    """The owner saw only "GitHub answered 400" (2026-11-18): github.com/login says why in "error", not "message"."""
    import http.server

    from swissarmybench_git.adapters.github import GitHubClient, GitHubError

    answers = [
        (
            400,
            {"error": "device_flow_disabled", "error_description": "Device Flow must be explicitly enabled."},
        ),
        (404, {"error": "incorrect_client_credentials"}),
        (400, {"error": "something_new", "error_description": "A made-up reason."}),
        (200, {"error": "device_flow_disabled"}),
    ]

    class Refuses(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            status, body = answers.pop(0)
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args: Any) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Refuses)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        client = GitHubClient(base, base, None)
        said = []
        for _ in range(4):
            with pytest.raises(GitHubError) as caught:
                client.device_code("made-up-client-id")
            said.append(str(caught.value))
        assert "tick Enable Device Flow" in said[0]
        assert "does not know this app's Client ID" in said[1]
        assert "A made-up reason." in said[2]
        assert "tick Enable Device Flow" in said[3]  # the same refusal on a 200 answer
    finally:
        server.shutdown()
