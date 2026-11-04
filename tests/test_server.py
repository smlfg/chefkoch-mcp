from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "mcp"

SEARCH_ROUTES = (
    ("ultimative", "search_ultimative_vegane_lasagne.json"),
    ("spinat", "search_vegetarische_spinat_lasagne.json"),
    ("vegane", "search_vegane_lasagne.json"),
    ("lasagne", "search_lasagne.json"),
)


class _FakeChefkochHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - von BaseHTTPRequestHandler vorgegeben
        parts = urlsplit(self.path)
        if parts.path == "/v2/recipes":
            query = " ".join(parse_qs(parts.query).get("query", []))
            for needle, filename in SEARCH_ROUTES:
                if needle in query:
                    self._send_json(filename)
                    return
            self._send_status(404)
            return
        if parts.path.startswith("/v2/recipes/"):
            recipe_id = parts.path.rsplit("/", 1)[-1]
            filename = f"recipe_{recipe_id}.json"
            if (FIXTURES / filename).is_file():
                self._send_json(filename)
                return
        self._send_status(404)

    def _send_json(self, filename: str) -> None:
        body = (FIXTURES / filename).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_status(self, status: int) -> None:
        body = json.dumps({"error": status}).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


@pytest.fixture(scope="module")
def fake_api() -> str:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeChefkochHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _server_params(base_url: str) -> StdioServerParameters:
    env = dict(os.environ)
    env["CHEFKOCH_BASE_URL"] = base_url
    env["CHEFKOCH_MIN_INTERVAL"] = "0"
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "chefkoch_mcp"],
        env=env,
    )


def _text(result: CallToolResult) -> str:
    return "\n".join(
        block.text for block in result.content if getattr(block, "type", None) == "text"
    )


def _list_tools(base_url: str):
    async def run():
        async with stdio_client(_server_params(base_url)) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await session.list_tools()

    return asyncio.run(run())


def _call(base_url: str, name: str, arguments: dict[str, Any]) -> CallToolResult:
    async def run():
        async with stdio_client(_server_params(base_url)) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await session.call_tool(name, arguments)

    return asyncio.run(run())


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_tools_list_has_three_read_only_tools(fake_api: str) -> None:
    result = _list_tools(fake_api)
    tools = {tool.name: tool for tool in result.tools}

    assert set(tools) == {"search_recipes", "get_recipe", "shopping_list"}
    for tool in tools.values():
        assert tool.description
        assert len(tool.description) >= 40
        assert tool.annotations is not None
        assert tool.annotations.title
        assert tool.annotations.readOnlyHint is True
        assert tool.annotations.destructiveHint is False
        assert tool.annotations.idempotentHint is True
        assert tool.annotations.openWorldHint is True
        properties = tool.inputSchema.get("properties") or {}
        assert properties
        for name, prop in properties.items():
            assert prop.get("description"), f"{tool.name}.{name} ohne Beschreibung"


def test_search_recipes_returns_structured_and_readable_result(fake_api: str) -> None:
    result = _call(fake_api, "search_recipes", {"query": "lasagne", "limit": 5})

    assert result.isError is False
    text = _text(result)
    assert "Lasagne" in text
    assert "745721177147257" in text
    assert result.structuredContent is not None
    assert result.structuredContent["query"] == "lasagne"
    assert result.structuredContent["results"][0]["id"] == "745721177147257"


def test_get_recipe_scales_ingredients(fake_api: str) -> None:
    result = _call(
        fake_api,
        "get_recipe",
        {"recipe": "2812481433250378", "portions": 4},
    )

    assert result.isError is False
    text = _text(result)
    assert "Die ultimative vegane Lasagne" in text
    assert "Portionen: 4 (Basis: 8)" in text
    assert result.structuredContent is not None
    assert result.structuredContent["requestedServings"] == 4


def test_get_recipe_accepts_numeric_id(fake_api: str) -> None:
    result = _call(
        fake_api,
        "get_recipe",
        {"recipe": 2812481433250378, "portions": 4},
    )

    assert result.isError is False
    text = _text(result)
    assert "Die ultimative vegane Lasagne" in text
    assert result.structuredContent is not None
    assert result.structuredContent["id"] == "2812481433250378"


def test_shopping_list_accepts_numeric_ids(fake_api: str) -> None:
    result = _call(
        fake_api,
        "shopping_list",
        {
            "recipes": [2812481433250378, 2114131340630587],
            "portions": 4,
        },
    )

    assert result.isError is False
    text = _text(result)
    assert "Knoblauchzehe(n)" in text
    assert result.structuredContent is not None
    assert [
        recipe["id"] for recipe in result.structuredContent["recipes"]
    ] == ["2812481433250378", "2114131340630587"]


def test_shopping_list_aggregates_ingredients(fake_api: str) -> None:
    result = _call(
        fake_api,
        "shopping_list",
        {
            "recipes": ["2812481433250378", "2114131340630587"],
            "portions": 4,
        },
    )

    assert result.isError is False
    text = _text(result)
    assert "Einkaufsliste (4 Portionen je Rezept)" in text
    assert "Knoblauchzehe(n)" in text
    assert "Käse, geriebener" in text
    assert result.structuredContent is not None
    items = {
        (item["name"], item["unit"]): item
        for item in result.structuredContent["items"]
    }
    assert items[("Knoblauchzehe(n)", "")]["amount"] == pytest.approx(4.67)


def test_error_next_steps_name_mcp_tools_instead_of_cli_commands(
    fake_api: str,
) -> None:
    missing = _call(fake_api, "get_recipe", {"recipe": "0000000000"})
    missing_text = _text(missing)
    assert missing.isError is True
    assert "Traceback" not in missing_text
    assert "Nächster Schritt: Prüfe die ID/URL oder nutze search_recipes." in (
        missing_text
    )
    assert "chefkoch suche" not in missing_text.lower()

    empty_query = _call(fake_api, "search_recipes", {"query": "   "})
    empty_text = _text(empty_query)
    assert empty_query.isError is True
    assert "Traceback" not in empty_text
    assert "search_recipes" in empty_text
    assert "chefkoch suche" not in empty_text.lower()


def test_unreachable_server_is_error_without_traceback() -> None:
    base_url = f"http://127.0.0.1:{_free_port()}"
    result = _call(base_url, "search_recipes", {"query": "lasagne"})

    assert result.isError is True
    text = _text(result)
    assert "Traceback" not in text
    assert "Netzwerkfehler" in text
    assert "Prüfe die Verbindung" in text


def test_version_and_help_exit_without_starting_server() -> None:
    for flag in ("--version", "--help"):
        completed = subprocess.run(
            [sys.executable, "-m", "chefkoch_mcp", flag],
            capture_output=True,
            text=True,
            timeout=20,
            env=dict(os.environ),
        )
        assert completed.returncode == 0, completed.stderr
        assert completed.stdout
