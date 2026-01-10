from fastapi import FastAPI
from pydantic import BaseModel
import psycopg
import os
import httpx

POSTGRES_USER = os.getenv("POSTGRES_USER", "lucky")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "lucky")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "postgres")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")

FEATURES_DB = "features_db"
TRAFFIC_DB = "traffic_db"
FEATURES_DSN = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{FEATURES_DB}"
TRAFFIC_DSN = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{TRAFFIC_DB}"

app = FastAPI(title="Feature Service")

class BuildResult(BaseModel):
    rows_written: int

def init_db():
    with psycopg.connect(FEATURES_DSN) as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS edge_hour_speed (
            edge_id INT NOT NULL,
            hour INT NOT NULL,
            avg_speed_kmh DOUBLE PRECISION NOT NULL,
            samples INT NOT NULL,
            PRIMARY KEY(edge_id, hour)
        );
        """)
        conn.commit()

@app.on_event("startup")
def startup():
    init_db()

@app.get("/health")
def health():
    return {"status": "ok", "service": "feature-service"}

@app.post("/features/rebuild", response_model=BuildResult)
def rebuild():
    # aggregate from traffic_db into features_db
    with psycopg.connect(TRAFFIC_DSN) as tconn:
        cur = tconn.execute("""
            SELECT edge_id,
                   EXTRACT(HOUR FROM ts)::INT AS hour,
                   AVG(speed_kmh) AS avg_speed,
                   COUNT(*) AS samples
            FROM observations
            GROUP BY edge_id, EXTRACT(HOUR FROM ts)::INT
        """)
        rows = cur.fetchall()

    with psycopg.connect(FEATURES_DSN) as fconn:
        fconn.execute("TRUNCATE edge_hour_speed;")
        written = 0
        for edge_id, hour, avg_speed, samples in rows:
            fconn.execute("""
                INSERT INTO edge_hour_speed(edge_id, hour, avg_speed_kmh, samples)
                VALUES (%s, %s, %s, %s)
            """, (edge_id, hour, float(avg_speed), int(samples)))
            written += 1
        fconn.commit()

    return BuildResult(rows_written=written)

@app.get("/features/edge-speed")
def get_edge_speed(edge_id: int, hour: int):
    hour = hour % 24
    with psycopg.connect(FEATURES_DSN) as conn:
        cur = conn.execute("""
            SELECT avg_speed_kmh, samples
            FROM edge_hour_speed
            WHERE edge_id=%s AND hour=%s
        """, (edge_id, hour))
        row = cur.fetchone()
    if not row:
        # fallback: return None to let predictor decide fallback speed
        return {"edge_id": edge_id, "hour": hour, "avg_speed_kmh": None, "samples": 0}
    return {"edge_id": edge_id, "hour": hour, "avg_speed_kmh": row[0], "samples": row[1]}
