"""The project's history (services/history.py; domain/history.py): release -> session -> change -> comment,
its one search (words and meaning), comments, a session's name and the agent's purpose, and Restore.

GET   /history                      the tree: Unreleased and each release with its sessions
GET   /history/sessions/{id}        a session and its changes (?release=)  (history session)
GET   /history/changes/{id}         a change with its difference and comments  (history change)
GET   /history/releases/{version}   a release (or Unreleased), its sessions and comments  (history release)
GET   /history/lines                ?path=&from=&to=: each line's last change, who, when  (history lines)
GET   /history/search               ?q=&mode=hybrid|words|meaning&release=&who=&kind=&file=  (history search)
POST  /history/comments             {change | session | release, words, as?}  (history comment)
POST  /history/comments/edit        {id, words}: the author's  (history comment_edit)
POST  /history/comments/delete      {id}: the author's  (history comment_delete)
POST  /history/comments/resolve     {id, reopen?}: a person's (403 for the agent)
POST  /history/sessions/name        {session?, name}: a person names their own session (403 for the agent)
POST  /history/purpose              {purpose, as?}: the agent's line for its own session  (history purpose)
POST  /history/restore              {change}: the file as before it (the agent's on Allow)  (history restore)
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.server.http import actor, agent_name, json_response, read_json, with_body
from swissarmybench.services.history import History


def routes(history: History) -> list[BaseRoute]:
    async def listing(request: Request) -> Response:
        return json_response(await history.listing(dict(request.query_params)))

    async def session(request: Request) -> Response:
        ident = request.path_params["id"]
        return json_response(await history.session(ident, request.query_params.get("release")))

    async def change(request: Request) -> Response:
        return json_response(await history.change(request.path_params["id"]))

    async def release(request: Request) -> Response:
        return json_response(await history.release(request.path_params["version"]))

    async def lines(request: Request) -> Response:
        return json_response(await history.lines(dict(request.query_params)))

    async def search(request: Request) -> Response:
        return json_response(await history.search(dict(request.query_params)))

    def event(action: str) -> Callable[[Request], Awaitable[Response]]:
        async def handle(request: Request) -> Response:
            body = await read_json(request)
            done = await history.comment_event(body, action, actor(request), agent_name(request))
            return json_response(done)

        return handle

    async def comment(request: Request) -> Response:
        body = await read_json(request)
        return json_response(await history.comment(body, actor(request), agent_name(request)))

    async def purpose(request: Request) -> Response:
        body = await read_json(request)
        return json_response(await history.purpose(body, actor(request), agent_name(request)))

    return [
        Route("/history", listing),
        Route("/history/sessions/{id}", session),
        Route("/history/changes/{id}", change),
        Route("/history/releases/{version}", release),
        Route("/history/search", search),
        Route("/history/lines", lines),
        Route("/history/comments", comment, methods=["POST"]),
        Route("/history/comments/edit", event("edit"), methods=["POST"]),
        Route("/history/comments/delete", event("delete"), methods=["POST"]),
        Route("/history/comments/resolve", event("resolve"), methods=["POST"]),
        Route("/history/sessions/name", with_body(history.name), methods=["POST"]),
        Route("/history/purpose", purpose, methods=["POST"]),
        Route("/history/restore", with_body(history.restore), methods=["POST"]),
    ]
