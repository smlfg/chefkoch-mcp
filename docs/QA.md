# QA chefkoch-mcp

## MCP-QA 04.11.2026 (MCP Inspector CLI, live chefkoch.de)

| Prüfung | Ergebnis |
|---|---|
| `tools/list` | 3 Tools PASS |
| `search_recipes` lasagne limit 5 | 5 Treffer, alle Titel enthalten "Lasagne" (total 2165) PASS |
| `get_recipe` numerische ID | FAIL -> behoben (dieser Commit) |
| `shopping_list` 2 Rezepte 4 Portionen | Liste ok, aber "0 Basilikum" FAIL -> behoben in chefkoch-cli 0.1.1 |
| `get_recipe` unbekannte ID | isError mit lesbarer Meldung, kein Traceback PASS |
| MCP-Gate MCP00-MCP07 | PASS |

## Fix-QA 01.12.2026 (Issue #1: Suche mit HTTP 406, Sortierung nach Bewertung)

| Prüfung | Ergebnis |
|---|---|
| `search_recipes` lasagne limit 5 gegen Fake-Server | jede Anfrage mit `limit` <= 100, kein HTTP 406 PASS |
| `search_recipes` min_bewertung 4 (Fake-Server) | holt bei Bedarf eine zweite Seite über `offset` PASS |
| `search_recipes` sort=bewertung (Fake-Server) | 4,78 Sterne/1257 Stimmen vor 5,0 Sternen/3 Stimmen PASS |
| `search_recipes` vegetarisch (Fake-Server) | Tag 32 an die API, keine Detailanfrage je Rezept PASS |
| Live `search_recipes` "linsen curry" limit 5 | "Rote Linsen-Curry mit Süßkartoffeln" (4,78/1266) auf Platz 1 PASS |
| Live `search_recipes` vegetarisch + max_zeit 60 | 5 Treffer, 1 Anfrage, kein 406 PASS |
| Live `search_recipes` schwierigkeit=pfiffig limit 10 | 5 Seiten mit offset 0..400, je limit 100 PASS |
| pytest | 36 passed PASS |
