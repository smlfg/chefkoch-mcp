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
