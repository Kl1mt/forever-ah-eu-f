#!/usr/bin/env bash
# Check (not a finding): what `fah export-dev` writes. Marker values are put into the account
# table of my copy fah_dev_j; the export is then listed file by file and searched for them.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; J="$(dirname "$(dirname "$HERE")")"; WT="$J/wt"
OUT="$(mktemp -d "$HERE/out.XXXXXX")"
bash "$J/repro/restore_live/prepare.sh"
psql -q -h 127.0.0.1 -p 54329 -U postgres -d fah_dev_j -c "UPDATE app_user SET username='zzmarkeruser', password_hash='zzmarkerhash'"
export DATABASE_URL="postgresql://postgres@127.0.0.1:54329/fah_dev_j" DATA_DIR="$OUT/data" DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/1/zzmarkerhook" APP_URL="https://zzmarkerdomain.example" PUBLIC_DOMAIN="zzmarkerdomain.example"
(cd "$WT/backend" && uv run -q fah export-dev --days 21 --top 400 --out "$OUT/export" 2>&1 | tail -2)
(cd "$WT/backend" && uv run -q python - "$OUT/export" <<'PY'
import sys, pathlib, polars as pl
root = pathlib.Path(sys.argv[1])
for p in sorted(root.rglob("*")):
    if p.is_dir(): continue
    rel = p.relative_to(root)
    if p.suffix == ".parquet" and len(rel.parts) == 1:
        print(f"{rel}: {', '.join(pl.read_parquet_schema(p))}")
    elif p.suffix != ".parquet":
        print(f"{rel}: {p.read_text()[:400]!r}")
norm = [p for p in root.rglob("*.parquet") if len(p.relative_to(root).parts) > 1]
print(f"{len(norm)} normalized snapshot files, columns: {', '.join(pl.read_parquet_schema(norm[0])) if norm else '-'}")
hits = [str(p.relative_to(root)) for p in root.rglob('*') if p.is_file() and b'zzmarker' in p.read_bytes()]
print("files that contain a marker (account name, password hash, webhook, domain):", hits or "none")
PY
)
