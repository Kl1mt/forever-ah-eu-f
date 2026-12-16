# Dev dataset

Market data exported from the Forever AH Trader VPS by `deploy/publish-dev-data.sh`.
Load it in a session (from the repository root):

    git fetch origin dev-data
    mkdir -p data/export/dev && git archive FETCH_HEAD | tar -x -C data/export/dev
    cd backend && uv run fah import-dev --src ../data/export/dev

`manifest.json` says when it was made and what it holds.
