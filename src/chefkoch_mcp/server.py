"""FastMCP-Server für Chefkoch.de – dünne Hülle um den Kern der chefkoch-cli."""

from __future__ import annotations

import argparse
import logging
import re
import sys
from typing import Annotated, Any, Callable, Literal, Sequence

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

from chefkoch_cli import service
from chefkoch_cli.client import ApiClient
from chefkoch_cli.errors import CliError
from chefkoch_cli.formatting import (
    format_recipe_text,
    format_search_line,
    format_shopping_text,
)

from . import __version__
from .search import search_recipes as search_recipes_service

logger = logging.getLogger("chefkoch_mcp")

READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=True,
)

mcp = FastMCP(
    "chefkoch",
    instructions=(
        "Read-only Zugriff auf Chefkoch.de: Rezepte suchen, Rezeptdetails mit "
        "skalierten Zutaten anzeigen und Einkaufslisten aus mehreren Rezepten "
        "erstellen. Alle Tools sind lesend und benötigen keinen Login."
    ),
)


def _result(text: str, data: dict[str, Any]) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=text)],
        structuredContent=data,
    )


def _error(message: str) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=message)],
        isError=True,
    )


_CLI_NEXT_STEP_REWRITES = (
    (
        re.compile(r"suche mit `chefkoch suche \.\.\.`"),
        "nutze search_recipes",
    ),
    (
        re.compile(r"oder `chefkoch suche \.\.\.`"),
        "oder search_recipes",
    ),
    (
        re.compile(r"Beispiel: chefkoch suche lasagne"),
        "Nutze search_recipes mit einem Suchbegriff, z. B. 'lasagne'.",
    ),
    (
        re.compile(r'Beispiel: chefkoch rezept "vegane lasagne"'),
        "Nutze get_recipe mit Name, ID oder URL.",
    ),
    (
        re.compile(
            r"Nutze eine ID/URL oder die interaktive Auswahl im Terminal\."
        ),
        "Nutze eine eindeutige ID/URL mit get_recipe.",
    ),
    (
        re.compile(r"`chefkoch suche [^`]*`"),
        "search_recipes",
    ),
    (
        re.compile(r"`chefkoch rezept [^`]*`"),
        "get_recipe",
    ),
    (
        re.compile(r"`chefkoch einkaufsliste [^`]*`"),
        "shopping_list",
    ),
)


def _next_step_for_mcp(next_step: str) -> str:
    """Ersetzt CLI-Befehle im nächsten Schritt durch die passenden MCP-Tools."""
    text = next_step
    for pattern, replacement in _CLI_NEXT_STEP_REWRITES:
        text = pattern.sub(replacement, text)
    return text


def _guard(action: Callable[[], CallToolResult]) -> CallToolResult:
    try:
        return action()
    except CliError as exc:
        message = exc.message
        if exc.next_step:
            next_step = _next_step_for_mcp(exc.next_step)
            message = f"{message} Nächster Schritt: {next_step}"
        return _error(message)
    except (httpx.TimeoutException, TimeoutError):
        return _error(
            "Zeitüberschreitung beim Abruf von Chefkoch.de. "
            "Nächster Schritt: Verbindung prüfen und erneut versuchen."
        )
    except httpx.HTTPError as exc:
        return _error(
            f"Netzwerkfehler beim Abruf von Chefkoch.de: {exc}. "
            "Nächster Schritt: Verbindung prüfen und erneut versuchen."
        )
    except OSError as exc:
        return _error(
            f"Verbindungsfehler zu Chefkoch.de: {exc}. "
            "Nächster Schritt: CHEFKOCH_BASE_URL und Netzwerk prüfen."
        )
    except Exception as exc:  # noqa: BLE001 - nie einen Traceback an den Client geben
        logger.exception("Unerwarteter Fehler in einem MCP-Tool")
        return _error(
            f"Unerwarteter Fehler: {exc}. "
            "Nächster Schritt: Eingaben prüfen oder es später erneut versuchen."
        )


@mcp.tool(
    name="search_recipes",
    annotations=ToolAnnotations(
        title="Rezepte suchen",
        readOnlyHint=READ_ONLY.readOnlyHint,
        destructiveHint=READ_ONLY.destructiveHint,
        idempotentHint=READ_ONLY.idempotentHint,
        openWorldHint=READ_ONLY.openWorldHint,
    ),
)
def search_recipes(
    query: Annotated[
        str,
        Field(description="Suchbegriff, z. B. 'lasagne' oder 'vegane suppe'."),
    ],
    limit: Annotated[
        int,
        Field(description="Treffer pro Seite (1 bis 100).", ge=1, le=100),
    ] = 10,
    vegetarisch: Annotated[
        bool,
        Field(description="Nur vegetarische Rezepte (Filter über die Tags der API)."),
    ] = False,
    vegan: Annotated[
        bool,
        Field(
            description=(
                "Nur vegane Rezepte (Filter über die Tags der API); "
                "schließt vegetarisch ein."
            )
        ),
    ] = False,
    max_zeit: Annotated[
        int | None,
        Field(
            description="Maximale Zubereitungszeit in Minuten (>= 0).",
            ge=0,
        ),
    ] = None,
    min_bewertung: Annotated[
        float | None,
        Field(
            description="Minimale Bewertung von 0 bis 5 Sternen.",
            ge=0,
            le=5,
        ),
    ] = None,
    schwierigkeit: Annotated[
        Literal["simpel", "normal", "pfiffig"] | None,
        Field(description="Schwierigkeitsgrad: simpel, normal oder pfiffig."),
    ] = None,
    sort: Annotated[
        Literal["bewertung", "zeit", "neu"],
        Field(
            description=(
                "Sortierung: bewertung (Standard, mit Stimmenzahl gewichtet), "
                "zeit oder neu."
            )
        ),
    ] = "bewertung",
    seite: Annotated[
        int,
        Field(description="Seite der clientseitig sortierten Treffer (>= 1).", ge=1),
    ] = 1,
) -> CallToolResult:
    """Search Chefkoch.de recipes by keyword with optional filters and return a ranked hit list.

    Use this when you need to discover recipes or narrow down candidates; use
    get_recipe instead to show one recipe's details, and shopping_list instead
    to combine ingredients from several recipes. The tool only reads from
    Chefkoch.de over the network and never writes or asks for confirmation. It
    returns structured result data plus a readable text summary.
    """

    def action() -> CallToolResult:
        with ApiClient() as client:
            data = search_recipes_service(
                client,
                query,
                vegetarisch=vegetarisch,
                vegan=vegan,
                max_zeit=max_zeit,
                min_bewertung=min_bewertung,
                schwierigkeit=schwierigkeit,
                sort=sort,
                limit=limit,
                seite=seite,
            )
        text = "\n".join(
            format_search_line(index, item)
            for index, item in enumerate(data.get("results") or [], start=1)
        )
        return _result(text, data)

    return _guard(action)


@mcp.tool(
    name="get_recipe",
    annotations=ToolAnnotations(
        title="Rezept anzeigen",
        readOnlyHint=READ_ONLY.readOnlyHint,
        destructiveHint=READ_ONLY.destructiveHint,
        idempotentHint=READ_ONLY.idempotentHint,
        openWorldHint=READ_ONLY.openWorldHint,
    ),
)
def get_recipe(
    recipe: Annotated[
        str | int,
        Field(
            description=(
                "Rezept-ID (auch als Zahl), Chefkoch-URL oder Suchbegriff, z. B. "
                "'2812481433250378', 2812481433250378, "
                "'https://www.chefkoch.de/rezepte/...' oder 'vegane lasagne'."
            )
        ),
    ],
    portions: Annotated[
        int | None,
        Field(
            description=(
                "Zielportionen für die Zutaten (>= 1); ohne Angabe gelten die "
                "Portionen des Rezepts."
            ),
            ge=1,
        ),
    ] = None,
) -> CallToolResult:
    """Show a single Chefkoch.de recipe with ingredient amounts scaled to the requested portions.

    Use this when you already have a recipe ID, URL or distinctive name; use
    search_recipes instead to browse by keyword, and shopping_list instead to
    aggregate ingredients across multiple recipes. The tool only reads from
    Chefkoch.de over the network, writes nothing and needs no confirmation. It
    returns structured recipe data plus a readable text summary.
    """

    def action() -> CallToolResult:
        servings = service.validate_servings(portions)
        with ApiClient() as client:
            data = service.load_recipe(client, str(recipe), servings)
        return _result(format_recipe_text(data), data)

    return _guard(action)


@mcp.tool(
    name="shopping_list",
    annotations=ToolAnnotations(
        title="Einkaufsliste erstellen",
        readOnlyHint=READ_ONLY.readOnlyHint,
        destructiveHint=READ_ONLY.destructiveHint,
        idempotentHint=READ_ONLY.idempotentHint,
        openWorldHint=READ_ONLY.openWorldHint,
    ),
)
def shopping_list(
    recipes: Annotated[
        list[str | int],
        Field(
            description=(
                "Rezept-IDs (auch als Zahl), Chefkoch-URLs oder Suchbegriffe; "
                "mindestens ein Eintrag."
            ),
            min_length=1,
        ),
    ],
    portions: Annotated[
        int | None,
        Field(
            description=(
                "Zielportionen für jedes Rezept (>= 1); ohne Angabe gelten die "
                "Portionen der Rezepte."
            ),
            ge=1,
        ),
    ] = None,
) -> CallToolResult:
    """Build one aggregated shopping list from several Chefkoch.de recipes with scaled ingredient amounts.

    Use this when you want combined quantities for a set of recipes; use
    get_recipe instead to inspect a single recipe, and search_recipes instead
    to find recipes by keyword first. The tool only reads from Chefkoch.de over
    the network, writes nothing and needs no confirmation. It returns
    structured list data plus a readable text summary.
    """

    def action() -> CallToolResult:
        servings = service.validate_servings(portions)
        loaded: list[dict[str, Any]] = []
        with ApiClient() as client:
            for reference in recipes:
                loaded.append(
                    service.load_recipe(client, str(reference), servings)
                )
        data = service.build_shopping_list(loaded, servings)
        return _result(format_shopping_text(data["items"], servings), data)

    return _guard(action)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chefkoch-mcp",
        description=(
            "MCP-Server für Chefkoch.de (stdio, ausschließlich lesend). "
            "Startet ohne Argumente den Server."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"chefkoch-mcp {__version__}",
    )
    parser.parse_args(argv)

    logging.basicConfig(
        level=logging.WARNING,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    mcp.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
