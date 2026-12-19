"""operations.md section 2: "Migrations run by themselves when the api and worker start."
Start the api (its lifespan included) on an empty database and look for the migrations table."""
import os, psycopg
from fastapi.testclient import TestClient
from fah.api.app import create_app
from fah.config import load_settings
s = load_settings()
with TestClient(create_app(s)) as c:
    r = c.get("/api/health")
    print("api started; GET /api/health ->", r.status_code, r.json())
with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
    print("schema_migrations after the api started:", conn.execute("SELECT to_regclass('schema_migrations')").fetchone()[0])
