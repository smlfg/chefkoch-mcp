# chefkoch-mcp – MCP-Schnittstelle

`chefkoch-mcp` stellt die lesenden Funktionen der
[`chefkoch-cli`](https://github.com/smlfg/chefkoch-cli) als MCP-Server über
stdio bereit. Der Server importiert den CLI-Kern (`chefkoch_cli.service` und
`chefkoch_cli.client`) und ruft dieselben Funktionen wie die Unterkommandos
`rezept` und `einkaufsliste` auf.

Die Suche (`chefkoch_mcp.search`) liegt im Server, weil der CLI-Kern seine
Treffer mit `limit=500` in einer Anfrage holt und die Chefkoch-API höchstens
100 Treffer je Anfrage annimmt (sonst HTTP 406, Issue #1). Der Server fragt
deshalb Seiten mit `offset` ab und gewichtet die Bewertung mit der
Stimmenzahl (Bayes-Mittel), damit Rezepte mit sehr wenigen Stimmen nicht
voranstehen.

## Meta

```mcp-meta
{"command": "chefkoch-mcp",
 "cli": "chefkoch",
 "base_url_env": "CHEFKOCH_BASE_URL",
 "secret_env": [],
 "env": {}}
```

`CHEFKOCH_BASE_URL` überschreibt die API-Basis (Standard
`https://api.chefkoch.de`) und wird von der Test-Harness auf den
Fake-Server gesetzt. Es gibt keine Secrets und keinen Login.

## Tools

Alle Tools sind ausschließlich lesend (`write: false`). Sie tragen
`annotations` mit `title`, `readOnlyHint`, `destructiveHint`,
`idempotentHint` und `openWorldHint`.

```mcp-tools
[{"tool": "search_recipes", "cli": "chefkoch suche", "write": false},
 {"tool": "get_recipe", "cli": "chefkoch rezept", "write": false},
 {"tool": "shopping_list", "cli": "chefkoch einkaufsliste", "write": false}]
```

| Tool | CLI-Befehl | Argumente |
|---|---|---|
| `search_recipes` | `chefkoch suche` | `query`, `limit`, `vegetarisch`, `vegan`, `max_zeit`, `min_bewertung`, `schwierigkeit`, `sort`, `seite` |
| `get_recipe` | `chefkoch rezept` | `recipe` (ID, URL oder Name), `portions` |
| `shopping_list` | `chefkoch einkaufsliste` | `recipes` (Liste aus ID, URL oder Name), `portions` |

Jedes Tool liefert strukturierte Daten (`structuredContent`) und zusätzlich
einen lesbaren Text. Fehler der CLI-Schicht werden als `isError` mit einer
lesbaren Meldung und einem nächsten Schritt zurückgegeben, nie als Traceback.

## Lesende Routen

Format wie `ux-routes` in `docs/UX.md`: `path` wird ohne Querystring exakt
verglichen, `query_contains` ist optional. Die Antwortdateien liegen relativ
zum Repo.

```mcp-routes
[{"method":"GET","path":"/v2/recipes","query_contains":"ultimative","response":"tests/fixtures/mcp/search_ultimative_vegane_lasagne.json","status":200,"content_type":"application/json"},
 {"method":"GET","path":"/v2/recipes","query_contains":"spinat","response":"tests/fixtures/mcp/search_vegetarische_spinat_lasagne.json","status":200,"content_type":"application/json"},
 {"method":"GET","path":"/v2/recipes","query_contains":"vegane","response":"tests/fixtures/mcp/search_vegane_lasagne.json","status":200,"content_type":"application/json"},
 {"method":"GET","path":"/v2/recipes","query_contains":"lasagne","response":"tests/fixtures/mcp/search_lasagne.json","status":200,"content_type":"application/json"},
 {"method":"GET","path":"/v2/recipes","query_contains":"bewertung","response":"tests/fixtures/mcp/search_bewertung.json","status":200,"content_type":"application/json"},
 {"method":"GET","path":"/v2/recipes","query_contains":"pagin","response":"tests/fixtures/mcp/search_pagin_seite1.json","status":200,"content_type":"application/json"},
 {"method":"GET","path":"/v2/recipes/2812481433250378","response":"tests/fixtures/mcp/recipe_2812481433250378.json","status":200,"content_type":"application/json"},
 {"method":"GET","path":"/v2/recipes/2114131340630587","response":"tests/fixtures/mcp/recipe_2114131340630587.json","status":200,"content_type":"application/json"}]
```

## Aufrufe

```mcp-calls
[{"tool": "search_recipes", "arguments": {"query": "lasagne", "limit": 5}, "expect": ["Lasagne", "745721177147257"]},
 {"tool": "search_recipes", "arguments": {"query": "bewertung", "limit": 5}, "expect": ["Rote Linsen-Curry mit Suesskartoffeln", "9000000000000002"]},
 {"tool": "get_recipe", "arguments": {"recipe": "2812481433250378", "portions": 4}, "expect": ["Die ultimative vegane Lasagne", "Naturtofu"]},
 {"tool": "shopping_list", "arguments": {"recipes": ["2812481433250378", "2114131340630587"], "portions": 4}, "expect": ["Knoblauchzehe(n)", "Käse, geriebener"]}]
```

## Geschäftsmodell

Die gehostete Remote-Version läuft unter
`mcp.human-agent-interface.com/chefkoch/mcp`. Ein Paid Tier bietet
Wochenplanung und Einkaufslisten-Export; B2B-Angebote adressieren
Retail-Media und Affiliate-Platzierungen rund um Lebensmittel.

## Veröffentlichung

- PyPI-Paket `chefkoch-mcp`, Start über `uvx chefkoch-mcp`.
- `server.json` für `mcp-publisher` (Name `io.github.smlfg/chefkoch-mcp`,
  Version gleich `pyproject.toml`).
- Listings bei Smithery (`smithery.yaml`) und Glama (`glama.json`).
- README mit `<!-- mcp-name: io.github.smlfg/chefkoch-mcp -->` und
  Config-Snippets für Claude Desktop, Claude Code und Cursor.
