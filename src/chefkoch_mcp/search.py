"""Suche über die Chefkoch-API mit Pagination, Filtern und Ranking.

Der CLI-Kern (``chefkoch-cli``) holt seine Treffer mit einer einzigen Anfrage
und ``limit=500``. Die Chefkoch-API nimmt höchstens 100 Treffer je Anfrage
entgegen und antwortet auf größere Werte mit HTTP 406 (Issue #1). Dieser
Server paginiert deshalb über ``offset`` und bleibt beim API-Limit.

Das Ranking gewichtet die Bewertung mit der Stimmenzahl (Bayes-Mittel), damit
Rezepte mit 5,0 Sternen aus drei Stimmen nicht vor beliebten Rezepten mit
vielen Stimmen landen (Issue #1, zweiter Punkt).
"""

from __future__ import annotations

from typing import Any

from chefkoch_cli.client import ApiClient
from chefkoch_cli.errors import NoResultsError, UsageError
from chefkoch_cli.parsing import (
    TAG_VEGAN,
    TAG_VEGETARISCH,
    normalize_search_payload,
)

API_MAX_LIMIT = 100
"""Treffer je Anfrage; so viel nimmt die Chefkoch-API entgegen."""

MAX_PAGES = 5
"""Seiten je Suche; entspricht einem Fenster von 500 Treffern."""

PRIOR_RATING = 4.0
"""Erwartungswert der Bewertung im Bayes-Mittel."""

PRIOR_VOTES = 10
"""Mindestgewicht des Erwartungswerts im Bayes-Mittel."""

DEFAULT_LIMIT = 10
SORT_CHOICES = ("bewertung", "zeit", "neu")
DIFFICULTIES = {"simpel": 1, "normal": 2, "pfiffig": 3}

__all__ = [
    "API_MAX_LIMIT",
    "DEFAULT_LIMIT",
    "MAX_PAGES",
    "search_recipes",
    "sort_results",
    "weighted_rating",
]


def _votes(item: dict[str, Any]) -> int:
    try:
        return max(0, int(item.get("numVotes") or 0))
    except (TypeError, ValueError):
        return 0


def weighted_rating(item: dict[str, Any]) -> float:
    """Bewertung mit der Stimmenzahl gewichten (Bayes-Mittel).

    Ein Rezept mit 5,0 Sternen aus drei Stimmen landet so nicht vor einem
    Rezept mit 4,7 Sternen aus über tausend Stimmen.
    """
    rating = item.get("rating")
    if rating is None:
        return 0.0
    try:
        value = float(rating)
    except (TypeError, ValueError):
        return 0.0
    votes = _votes(item)
    if votes == 0:
        return value
    return (PRIOR_VOTES * PRIOR_RATING + value * votes) / (PRIOR_VOTES + votes)


def sort_results(items: list[dict[str, Any]], sort: str) -> list[dict[str, Any]]:
    """Treffer sortieren; bei Gleichstand bleibt die Reihenfolge der API."""
    if sort == "zeit":
        return sorted(
            items,
            key=lambda item: (
                item.get("preparationTime")
                if item.get("preparationTime") is not None
                else float("inf"),
                -weighted_rating(item),
            ),
        )
    if sort == "neu":
        return sorted(
            items,
            key=lambda item: (
                str(item.get("createdAt") or ""),
                str(item.get("id") or ""),
            ),
            reverse=True,
        )
    return sorted(
        items,
        key=lambda item: (
            -weighted_rating(item),
            -_votes(item),
        ),
    )


def _matches(
    item: dict[str, Any],
    *,
    max_zeit: int | None,
    min_bewertung: float | None,
    difficulty: int | None,
) -> bool:
    if max_zeit is not None:
        preparation = item.get("preparationTime")
        if preparation is None or preparation > max_zeit:
            return False
    if min_bewertung is not None:
        rating = item.get("rating")
        if rating is None or rating < min_bewertung:
            return False
    if difficulty is not None and item.get("difficulty") != difficulty:
        return False
    return True


def _tagged(item: dict[str, Any], tags: int | None) -> dict[str, Any]:
    """Ergebnis um die Vegan-Flags des API-Tag-Filters ergänzen."""
    if tags is None:
        return item
    item = dict(item)
    item["vegetarian"] = True
    item["vegan"] = True if tags == TAG_VEGAN else None
    return item


def _validate(
    *,
    limit: int,
    seite: int,
    max_zeit: int | None,
    min_bewertung: float | None,
    schwierigkeit: str | None,
    sort: str,
) -> None:
    if limit < 1 or limit > API_MAX_LIMIT:
        raise UsageError(
            f"limit muss zwischen 1 und {API_MAX_LIMIT} liegen.",
            next_step="Nutze zum Beispiel limit=10.",
        )
    if seite < 1:
        raise UsageError(
            "seite muss mindestens 1 sein.",
            next_step="Nutze zum Beispiel seite=1.",
        )
    if max_zeit is not None and max_zeit < 0:
        raise UsageError(
            "max_zeit darf nicht negativ sein.",
            next_step="Nutze zum Beispiel max_zeit=30.",
        )
    if min_bewertung is not None and not 0 <= min_bewertung <= 5:
        raise UsageError(
            "min_bewertung muss zwischen 0 und 5 liegen.",
            next_step="Nutze zum Beispiel min_bewertung=4.",
        )
    if schwierigkeit is not None and schwierigkeit not in DIFFICULTIES:
        raise UsageError(
            f"Unbekannte Schwierigkeit: {schwierigkeit!r}.",
            next_step="Erlaubt sind simpel, normal oder pfiffig.",
        )
    if sort not in SORT_CHOICES:
        raise UsageError(
            f"Unbekannte Sortierung: {sort!r}.",
            next_step="Erlaubt sind bewertung, zeit oder neu.",
        )


def search_recipes(
    client: ApiClient,
    query: str,
    *,
    vegetarisch: bool = False,
    vegan: bool = False,
    max_zeit: int | None = None,
    min_bewertung: float | None = None,
    schwierigkeit: str | None = None,
    sort: str = "bewertung",
    limit: int = DEFAULT_LIMIT,
    seite: int = 1,
) -> dict[str, Any]:
    """Rezepte suchen, filtern, sortieren und seitenweise ausgeben.

    Die API-Limitierung von 100 Treffern je Anfrage wird eingehalten und über
    ``offset`` paginiert; ``MAX_PAGES`` begrenzt das Suchfenster. Weitere
    Seiten werden nur geholt, wenn ein Filter die Treffer der ersten Seite
    zu stark einschränkt.
    """
    text = str(query or "").strip()
    if not text:
        raise UsageError(
            "Der Suchbegriff fehlt.",
            next_step="Nutze search_recipes mit einem Suchbegriff, z. B. 'lasagne'.",
        )
    _validate(
        limit=limit,
        seite=seite,
        max_zeit=max_zeit,
        min_bewertung=min_bewertung,
        schwierigkeit=schwierigkeit,
        sort=sort,
    )
    difficulty = DIFFICULTIES[schwierigkeit] if schwierigkeit is not None else None

    tags = TAG_VEGAN if vegan else TAG_VEGETARISCH if vegetarisch else None
    needed = limit * seite
    collected: list[dict[str, Any]] = []
    total = 0
    offset = 0

    for _ in range(MAX_PAGES):
        payload = client.search(
            text,
            limit=API_MAX_LIMIT,
            offset=offset,
            minimum_rating=min_bewertung,
            maximum_time=max_zeit,
            tags=tags,
        )
        count, page_items = normalize_search_payload(payload)
        total = count
        for item in page_items:
            if _matches(
                item,
                max_zeit=max_zeit,
                min_bewertung=min_bewertung,
                difficulty=difficulty,
            ):
                collected.append(_tagged(item, tags))
        offset += len(page_items)
        if len(collected) >= needed or not page_items or offset >= total:
            break

    ordered = sort_results(collected, sort)
    page_items = ordered[(seite - 1) * limit : seite * limit]
    if not page_items:
        raise NoResultsError(
            f"Keine Treffer für {text!r} mit diesen Filtern.",
            next_step="Entferne einen Filter oder nutze einen anderen Suchbegriff.",
        )

    return {
        "query": text,
        "page": seite,
        "limit": limit,
        "total": total,
        "count": len(page_items),
        "results": page_items,
    }
