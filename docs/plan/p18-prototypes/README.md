# Prototype of the import (P18)

Throwaway code of 2026-12-24 that tested the rules of `docs/spec/13-addon-import.md` before they
were agreed. **Where they differ, the spec wins.** Sessions B1 and B2 make their code and tests
from it; B2 deletes this folder. It is not linted, not typed and no part of the tool.

| File | What it is |
|---|---|
| `imp13.py` | The import, sections 1 to 5: reading, storing, `interpret`, booking, undo, stock, wallet. Doubtful rules are switches in `Rules`; the defaults are the readings that gave the right ledger. It uses the real ledger (`fah.ledger.core`). Its `read_upload` reads the files of the real addon and fills in what that leaves out (`LEFT_OUT`) |
| `game13.py` | A small game that knows the truth: auctions, letters, crafts, merchants, two computers |
| `evenings13.py`, `sim13.py` | Random evenings: the game writes records, a player answers the page, the ledger is compared with the truth |
| `tables13.py` | Every table and worked example of the spec |
| `kit.py`, `cases*.py` | Helpers to write a few records by hand; the smallest case for each finding of the review |
| `stock13.py`, `split13.py` | Stock in the middle of play; many uploads against one |

Run from `backend/`:

```bash
uv run python ../docs/plan/p18-prototypes/tables13.py
uv run python ../docs/plan/p18-prototypes/evenings13.py --help
uv run python ../docs/plan/p18-prototypes/cases.py
```
