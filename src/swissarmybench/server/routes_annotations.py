"""Annotations, saved and shared, and the pinned documents on Home (services/annotations.py, services/pins.py;
the owner, 2026-12-02). Anyone resolves a note but the agent; a note's words and its Delete are its author's
(an agent's note: that agent's, by its own command, or a person's).

GET   /annotations  ?path=&resolved=1: a document's notes, each placed on its file as it is now
      (workbench_window comments)
GET   /annotations/counts  each document's open notes
POST  /annotations  {path, cell?, words, place | rendered | anchor | line, as?}: a new note (workbench_window
      comments.add: the agent's signed with its model's name)
POST  /annotations/edit  {id, words}: the author's new words (a person's own)
POST  /annotations/resolve  {id, reopen?}: anyone's but the agent's
POST  /annotations/delete  {id}: the author's (workbench_window comments.remove: the agent's own)
POST  /annotations/sent  {ids}: the user's Send to agent marks them sent
GET   /project/pins  Home's pinned documents as cards  (project_pins)
POST  /project/pins  {action: pin | unpin | move, path, to?}  (project_pins)
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.server.http import actor, agent_name, json_response, read_json, with_body
from swissarmybench.services.annotations import Annotations
from swissarmybench.services.pins import Pins


def routes(annotations: Annotations, pins: Pins) -> list[BaseRoute]:
    async def listing(request: Request) -> Response:
        return json_response(await annotations.listing(dict(request.query_params)))

    async def counts(_: Request) -> Response:
        return json_response(await annotations.counts())

    async def add(request: Request) -> Response:
        body = await read_json(request)
        return json_response(await annotations.add(body, actor(request), agent_name(request)))

    async def delete(request: Request) -> Response:
        body = await read_json(request)
        return json_response(await annotations.delete(body, actor(request), agent_name(request)))

    async def cards(_: Request) -> Response:
        return json_response(await pins.cards())

    return [
        Route("/annotations", listing),
        Route("/annotations", add, methods=["POST"]),
        Route("/annotations/counts", counts),
        Route("/annotations/edit", with_body(annotations.edit), methods=["POST"]),
        Route("/annotations/resolve", with_body(annotations.resolve), methods=["POST"]),
        Route("/annotations/delete", delete, methods=["POST"]),
        Route("/annotations/sent", with_body(annotations.sent), methods=["POST"]),
        Route("/project/pins", cards),
        Route("/project/pins", with_body(pins.change), methods=["POST"]),
    ]
