# P15 session 4: brief for every fixer (read all of it before anything else)

You are a subagent in session 4 of phase P15, the code review of Forever AH Trader. The
reading is done: seven reviewers confirmed 59 findings, each with a failing test or
script. Your job is to **fix** the findings named in your task. You work in your own git
worktree; other fixers work in theirs at the same time on other files.

## What does not apply to you

`CLAUDE.md` is loaded for you. Its sections "Start of every session" and "End of every
session" are the lead's work, not yours:

- Do **not** read `docs/plan/STATUS.md`, the phase files or `docs/plan/review-P15.md`
  (they are long), except the line ranges your task names.
- Do **not** edit `docs/plan/STATUS.md`, `docs/plan/review-P15.md`,
  `docs/plan/review-P15-session3.md`, `docs/plan/FACTS.md`,
  `frontend/src/help/whats-new.md` or anything under `docs/plan/review-P15-repro/`
  (copy tests out of it; the lead deletes the folder at the end).
- Do **not** push, open a pull request, switch branches or touch another worktree.
- Stay inside the files your task gives you. If a fix needs a line in another fixer's
  file, make the smallest possible edit and name the file and line in your report under
  "For the lead"; if it needs more than a few lines there, do not make it: report it.

The "Hard rules", "Stack" and "Working style" of `CLAUDE.md` apply in full: money is
integer copper (round half up), time is UTC in storage and `Europe/Paris` for bins,
insufficient data means no number, recommendations are limit orders, no secret anywhere,
no new dependency, never guess an API field or a game rule.

## Method, per finding

1. Read your section of `docs/plan/review-P15-session3.md` (the line range in your task):
   the findings table, "To check", "Spec to correct", "Checked and right". The table's
   last columns name the reproduction (`repro/...` is relative to
   `docs/plan/review-P15-repro/<area>/`) and the reviewer's proposed fix. The proposal is
   a suggestion; read the code and decide.
2. A failing test first. Take the finding's test from the repro folder into the suite
   (backend: `backend/tests/`, in the module's existing test file or
   `test_review_p15_<area>.py`; frontend: next to the other tests), adapt it to the
   suite's conventions, see it fail for the reason the finding gives, fix, see it pass.
   A finding confirmed by a script only gets a test written from the script.
3. One commit per finding, or per group of findings that one change fixes. Message:
   `P15: <id> <one sentence saying what holds now>`, ending with these two lines:

   ```
   Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
   Claude-Session: https://claude.ai/code/session_01TCarrMWzYeFxfvpW6WmoBc
   ```

4. Size. Fix what is small and covered by its test. If a fix turns out large (a design
   change, or clearly more than about 150 lines), or needs a decision of the user that
   your task does not give, do not build it: record it in your report with what you
   found, your proposal and a proposed phase, and go on with the next finding.
5. **Never change an expected value of a spec example or of an existing test to get
   green.** If an existing test fails after your fix and you are sure it encoded the
   defect, change it and list it in your report under "For the lead" with the old value,
   the new value and the reason. If a spec example or a `FACTS.md` entry looks wrong,
   stop work on that finding and report it.
6. Specs. Your section's "Spec to correct" list is yours: correct the spec file so that
   it says what the code does (specs are the source of truth and must match the code).
   Where a correction is a decision and not a fact, do not decide: list it in the report.
   A fix that changes behaviour a spec describes changes that spec sentence in the same
   commit. A new formula in a spec needs a worked example, and the example a unit test.
7. What users see. If a page behaves differently after your fix, update that page's help
   article under `frontend/src/help/` (a test checks the articles: run it), and describe
   the change in plain words in your report under "For what's new". The user-facing
   texts of this project are plain, short sentences without jargon.
8. Not in scope: new features beyond the fix, refactoring without a defect, anything in
   `pipeline/lifecycle.py` or anything else that changes stored history
   (`PIPELINE_VERSION` stays 4). If a fix needs one of these, report it instead.
9. Migrations only if needed, under the number your task gives. Migrations 0001 to 0018
   are merged and are never edited.
10. "To check" items of your section: check each (run it), then either it is a defect
    (treat it as a finding: test, fix or record) or it is fine (say so, with what you
    ran).

## Environment

- Backend: `cd backend && uv sync`, then
  `export DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah_test_<your letter>`.
  That database exists and is yours alone. The server is shared with the other fixers:
  never run `scripts/dev-db.sh stop` or `reset`, never use `fah_test` or another
  letter's database (the `db` fixture drops the public schema at every test). If a
  repro needs a scratch database, create one named `fah_test_<your letter>_<name>`.
- `uv run pytest -q <files>` while you work; the whole suite (about 760 tests) at the
  end. `uv run ruff check && uv run ruff format --check`, `uv run mypy`.
- Frontend, only if you change it: `cd frontend && npm ci`, then `npm run typecheck`,
  `npm run lint`, `npm test`. No Playwright unless your task asks for it.
- There is no Docker daemon here. The machine has 4 cores shared by four fixers: do not
  run the whole suite more often than you need.
- Keep your context lean: search before reading, read files in ranges, do not print
  large files or long test output (`-q`, `tail`).

## Report

Write `docs/plan/review-P15-session4/<your letter>.md` as you go and commit it with each
fix, so that an interruption loses nothing. Sections:

- **Fixed**: a table `id | what holds now | test | commit`.
- **Recorded, not fixed**: `id | why not | proposal | proposed phase`.
- **Spec corrected**: file, section, old sentence in short, new sentence in short.
- **To check: results**.
- **For what's new**: the user-visible changes, in plain words.
- **For the lead**: decisions needed, edits outside your files, existing tests whose
  expectation you changed and why, anything the next phase must know.

Plain words, short sentences: the user reads this file.

## When you are done

The whole backend suite, `ruff check`, `ruff format --check` and `mypy` pass; if you
changed the frontend, `typecheck`, `lint` and `npm test` pass. Everything is committed
(`git status` is clean). Your final message to the lead is at most 25 lines: how many
fixed and how many recorded, the suite's result with the number of tests, what the lead
must decide, and the files outside your area that you touched. No code in it; the detail
is in your report file.
