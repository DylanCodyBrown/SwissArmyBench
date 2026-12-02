"""The Workbench (services/workbench.py): notebooks and scripts in their own window, and the kernels that
run them. The golden rule (the owner, 2026-11-14): the agent may do all of it too, running code included.

  GET    /workbench                         the page (its own window, opened from the grid page's tab)
  GET    /workbench/home                    where Save as starts, and the recent files (each with what its
                                            card may do: `delete` trash, library or none)
  POST   /workbench/recent/remove {"path"}  a file taken off the recent list (nothing deleted)
  POST   /workbench/open      {"path"}      a notebook's cells or a script's text
  POST   /workbench/save      {"path", "cells" | "text", "modified", "force"}
  POST   /workbench/markdown  {"text" | "path", "block"?, "to"?, "after"?, "task"?, "done"?}: a Markdown
                                            file's blocks; one edited, added or its task box ticked (a
                                            path alone: the file is saved)
  GET    /workbench/picture   ?path=        a picture beside a document, for its preview (pictures only)
  POST   /workbench/export-picture {"path", "format", "data"}: a diagram's preview saved beside its file
  POST   /workbench/rename    {"path", "to"}: a notebook, a SQL file or a loose script renamed in its folder
                                            (a tab's Rename…; a project's .py: /scripts/files/move)
  GET    /workbench/pythons                 the Pythons a kernel can run in (this server's own first)
  GET    /workbench/environments            what New environment offers: libraries, presets, versions
  POST   /workbench/environments  {"folder", "python", "packages", "document"}: make one; its progress
                                            as it goes, one JSON object a line, the last {"done": ...}
  POST   /workbench/environment   {"path", "python"}: remember the Python chosen for a document
  POST   /workbench/kernels   {"python", "path"}   start one, for a document
  POST   /workbench/kernels/{id}/execute    {"code", "kind", "connection"}: the outputs as they come,
                                            one JSON object a line, the last {"done": ...}
  POST   /workbench/kernels/{id}/input      {"value"}: the line typed for input(), getpass or pdb
  POST   /workbench/kernels/{id}/is-complete {"code"}: a whole statement yet? (the console's Enter)
  POST   /workbench/window               {"command", "args"}: run a command of the window's palette there
  POST   /workbench/window/{id}          the window's answer: {"result"} or {"error"} (only the window)
  POST   /workbench/statement            {"code", "line"}: the statement there (Ctrl+Enter), the next
  POST   /workbench/kernels/{id}/complete   {"code", "offset"}: the kernel's completions there
  POST   /workbench/kernels/{id}/inspect    {"code", "offset"}: the signature and help of the name there
  GET    /workbench/kernels/{id}/variables  the Variables overlay (values of secrets never included)
  POST   /workbench/kernels/{id}/grid       {"name"}: open a table variable as a grid
  POST   /workbench/kernels/{id}/structure  {"name"}: open a dict or list variable on the Structures page
  POST   /workbench/html/fill               {"html" or "markdown", "values"}: an HTML cell's design (a
                                            Markdown cell's text), its names filled
  POST   /workbench/kernels/{id}/html-marks {"names"}: a mark of what each name would draw now
  POST   /workbench/kernels/{id}/interrupt, /restart       DELETE /workbench/kernels/{id}
         (a document of the open project runs in the project's ONE session: start answers the same
         kernel for each, Interrupt and Restart are the session's, DELETE leaves it running for the
         others; DELETE ?session=1 stops it)
  POST   /workbench/handoffs  {"document", "kernel"?, "to"?}   a document moving to another window
  GET    /workbench/handoffs/{id}  taken yet?   POST .../take {"window"}   DELETE: not taken, it stays
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.domain import workbench_pages
from swissarmybench.server.http import (
    actor,
    agent_name,
    error_as,
    json_lines,
    json_response,
    off_loop,
    read_json,
    with_body,
)
from swissarmybench.services.code_files import CodeFiles
from swissarmybench.services.workbench import Workbench
from swissarmybench.services.workbench_window import WindowRefused, WindowUnanswered, WorkbenchWindow


def routes(
    workbench: Workbench, window: WorkbenchWindow, code_files: CodeFiles | None = None
) -> list[BaseRoute]:
    async def home(request: Request) -> Response:
        return json_response(await off_loop(workbench.home))

    async def forget_recent(request: Request) -> Response:
        body = await read_json(request)
        path = body.get("path") if isinstance(body, dict) else None
        return json_response(await off_loop(workbench.forget_recent, path))

    async def open_document(request: Request) -> Response:
        body = await read_json(request)
        found = workbench.open(body.get("path") if isinstance(body, dict) else None)
        # The page it opens on (notebooks or scripts: the owner, 2026-11-21), and its text's hash (the
        # file_changed notice is compared with it).
        digest = await code_files.hash_now(found["path"]) if code_files else None
        return json_response(
            found | {"page": workbench_pages.page_of_kind(found.get("kind")), "hash": digest}
        )

    async def save(request: Request) -> Response:
        saved = workbench.save(await read_json(request), actor(request))
        # Every window holding the file reloads it (services/code_files.py: the file_changed notice).
        digest = await code_files.touched(saved["path"], actor(request)) if code_files else None
        return json_response(saved | {"hash": digest})

    async def pythons(request: Request) -> Response:
        return json_response(await off_loop(workbench.pythons))

    async def environments(request: Request) -> Response:
        return json_response(workbench.environments())

    async def create_environment(request: Request) -> Response:
        return json_lines(workbench.create_environment(await read_json(request)))

    async def choose_environment(request: Request) -> Response:
        return json_response(await off_loop(workbench.choose_environment, await read_json(request)))

    async def start(request: Request) -> Response:
        body = await read_json(request) if int(request.headers.get("content-length") or 0) else {}
        return json_response(await workbench.start(body))

    async def execute(request: Request) -> Response:
        outputs = workbench.execute(request.path_params["kernel"], await read_json(request), actor(request))
        return json_lines(outputs)

    async def answer_input(request: Request) -> Response:
        return json_response(workbench.answer_input(request.path_params["kernel"], await read_json(request)))

    async def window_command(request: Request) -> Response:
        """Any command of the Workbench window's palette, run there (the agent's workbench_window)."""
        body = await read_json(request)
        if not isinstance(body, dict):
            raise ValueError('Send {"command": "...", "args": {...}}.')
        try:
            result = await window.ask(
                body.get("command"), body.get("args"), actor(request), body.get("page"), agent_name(request)
            )
        except WindowRefused as error:
            return error_as(error, 409)
        except WindowUnanswered as error:
            return error_as(error, 504)
        return json_response({"result": result})

    async def window_answer(request: Request) -> Response:
        """The window's answer to a command. Only the window may send it."""
        if actor(request) == "agent":
            return Response("Only the Workbench window answers its commands.", status_code=403)
        waiting = window.waiting(request.path_params["request"])
        if waiting is None:
            return Response(
                "No command is waiting for that answer (it finished or timed out).", status_code=404
            )
        if not window.answer(waiting, await read_json(request)):
            return Response("That command is over (it timed out or was answered).", status_code=409)
        return json_response({"received": True})

    async def statement(request: Request) -> Response:
        return json_response(workbench.statement(await read_json(request)))

    async def is_complete(request: Request) -> Response:
        return json_response(
            await workbench.is_complete(request.path_params["kernel"], await read_json(request))
        )

    async def complete(request: Request) -> Response:
        return json_response(
            await workbench.complete(request.path_params["kernel"], await read_json(request))
        )

    async def inspect(request: Request) -> Response:
        return json_response(await workbench.inspect(request.path_params["kernel"], await read_json(request)))

    async def variables(request: Request) -> Response:
        return json_response(await workbench.variables(request.path_params["kernel"]))

    async def html_fill(request: Request) -> Response:
        return json_response(workbench.html_fill(await read_json(request)))

    async def html_marks(request: Request) -> Response:
        return json_response(
            await workbench.html_marks(request.path_params["kernel"], await read_json(request))
        )

    async def grid(request: Request) -> Response:
        return json_response(await workbench.grid(request.path_params["kernel"], await read_json(request)))

    async def structure(request: Request) -> Response:
        body = await read_json(request)
        return json_response(await workbench.structure(request.path_params["kernel"], body))

    async def interrupt(request: Request) -> Response:
        await workbench.interrupt(request.path_params["kernel"])
        return json_response({"ok": True})

    async def restart(request: Request) -> Response:
        await workbench.restart(request.path_params["kernel"])
        return json_response({"ok": True})

    async def stop(request: Request) -> Response:
        # A document closed: its own kernel stops; the project's one session goes on (?session=1 stops it).
        everything = request.query_params.get("session") in ("1", "true")
        return json_response(await workbench.leave(request.path_params["kernel"], everything))

    async def hand_off(request: Request) -> Response:
        return json_response(await workbench.hand_off(await read_json(request)))

    async def handoff(request: Request) -> Response:
        return json_response(workbench.handoff(request.path_params["handoff"]))

    async def take_handoff(request: Request) -> Response:
        return json_response(workbench.take_handoff(request.path_params["handoff"], await read_json(request)))

    async def cancel_handoff(request: Request) -> Response:
        return json_response(workbench.cancel_handoff(request.path_params["handoff"]))

    async def markdown(request: Request) -> Response:
        body = await read_json(request)
        done = workbench.text.markdown(body, actor(request))
        if done["written"] and code_files and isinstance(body, dict):  # the agent's edit: every tab follows
            done["hash"] = await code_files.touched(str(body.get("path")), actor(request))
        return json_response(done)

    async def export_picture(request: Request) -> Response:
        return json_response(workbench.text.export_picture(await read_json(request), actor(request)))

    async def picture(request: Request) -> Response:
        # A picture beside a document, for its preview: never a page of the app's origin (an SVG opened at
        # this address runs nothing: sandboxed, no script, no network).
        data, mime = workbench.text.picture(request.query_params.get("path"))
        headers = {
            "Cache-Control": "private, no-cache",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
        }
        return Response(data, media_type=mime, headers=headers)

    async def notebook_flow(request: Request) -> Response:
        return json_response(workbench.flow(await read_json(request)))

    return [
        Route("/workbench/home", home),
        Route("/workbench/recent/remove", forget_recent, methods=["POST"]),
        Route("/workbench/notebook/flow", notebook_flow, methods=["POST"]),
        Route("/workbench/open", open_document, methods=["POST"]),
        Route("/workbench/save", save, methods=["POST"]),
        Route("/workbench/rename", with_body(workbench.rename), methods=["POST"]),
        Route("/workbench/markdown", markdown, methods=["POST"]),
        Route("/workbench/picture", picture),
        Route("/workbench/export-picture", export_picture, methods=["POST"]),
        Route("/workbench/pythons", pythons),
        Route("/workbench/environments", environments),
        Route("/workbench/environments", create_environment, methods=["POST"]),
        Route("/workbench/environment", choose_environment, methods=["POST"]),
        Route("/workbench/kernels", start, methods=["POST"]),
        Route("/workbench/statement", statement, methods=["POST"]),
        Route("/workbench/window", window_command, methods=["POST"]),
        Route("/workbench/window/{request}", window_answer, methods=["POST"]),
        Route("/workbench/kernels/{kernel}/execute", execute, methods=["POST"]),
        Route("/workbench/kernels/{kernel}/input", answer_input, methods=["POST"]),
        Route("/workbench/kernels/{kernel}/is-complete", is_complete, methods=["POST"]),
        Route("/workbench/kernels/{kernel}/complete", complete, methods=["POST"]),
        Route("/workbench/kernels/{kernel}/inspect", inspect, methods=["POST"]),
        Route("/workbench/kernels/{kernel}/variables", variables),
        Route("/workbench/kernels/{kernel}/grid", grid, methods=["POST"]),
        Route("/workbench/kernels/{kernel}/structure", structure, methods=["POST"]),
        Route("/workbench/kernels/{kernel}/html-marks", html_marks, methods=["POST"]),
        Route("/workbench/html/fill", html_fill, methods=["POST"]),
        Route("/workbench/kernels/{kernel}/interrupt", interrupt, methods=["POST"]),
        Route("/workbench/kernels/{kernel}/restart", restart, methods=["POST"]),
        Route("/workbench/kernels/{kernel}", stop, methods=["DELETE"]),
        Route("/workbench/handoffs", hand_off, methods=["POST"]),
        Route("/workbench/handoffs/{handoff}", handoff),
        Route("/workbench/handoffs/{handoff}/take", take_handoff, methods=["POST"]),
        Route("/workbench/handoffs/{handoff}", cancel_handoff, methods=["DELETE"]),
    ]
