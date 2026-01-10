from fastapi import FastAPI
from pydantic import BaseModel, Field
import psycopg
import os
from datetime import datetime

POSTGRES_USER = os.getenv("POSTGRES_USER", "lucky")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "lucky")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "postgres")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")

DB_NAME = "traffic_db"
DSN = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{DB_NAME}"

app = FastAPI(title="Traffic Data Service")

class ObsIn(BaseModel):
    edge_id: int
    ts: datetime
    speed_kmh: float = Field(gt=0, lt=250)

def init_db():
    with psycopg.connect(DSN) as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS observations (
            id SERIAL PRIMARY KEY,
            edge_id INT NOT NULL,
            ts TIMESTAMP NOT NULL,
            speed_kmh DOUBLE PRECISION NOT NULL
        );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS obs_edge_ts_idx ON observations(edge_id, ts);")
        conn.commit()

@app.on_event("startup")
def startup():
    init_db()

@app.get("/health")
def health():
    return {"status": "ok", "service": "traffic-data-service"}

@app.post("/traffic/observations")
def add_observation(obs: ObsIn):
    with psycopg.connect(DSN) as conn:
        conn.execute(
            "INSERT INTO observations(edge_id, ts, speed_kmh) VALUES (%s, %s, %s)",
            (obs.edge_id, obs.ts, obs.speed_kmh)
        )
        conn.commit()
    return {"ok": True}

@app.get("/traffic/observations")
def list_observations(edge_id: int | None = None, limit: int = 200):
    limit = max(1, min(limit, 2000))
    with psycopg.connect(DSN) as conn:
        if edge_id is None:
            cur = conn.execute(
                "SELECT id, edge_id, ts, speed_kmh FROM observations ORDER BY ts DESC LIMIT %s",
                (limit,)
            )
        else:
            cur = conn.execute(
                "SELECT id, edge_id, ts, speed_kmh FROM observations WHERE edge_id=%s ORDER BY ts DESC LIMIT %s",
                (edge_id, limit)
            )
        rows = cur.fetchall()
    return [{"id": r[0], "edge_id": r[1], "ts": r[2].isoformat(), "speed_kmh": r[3]} for r in rows]
