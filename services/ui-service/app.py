from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
import httpx

from datetime import datetime, timedelta
import random

# Inside Docker network, the gateway is reachable by service name
GATEWAY = "http://api-gateway:8080"

app = FastAPI(title="Lucky UI Service")
templates = Jinja2Templates(directory="templates")


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/health")
def health():
    return {"status": "ok", "service": "ui-service"}


# ---------------------------
# Server-side forwarding APIs
# ---------------------------

@app.get("/api/nodes")
async def api_list_nodes():
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(f"{GATEWAY}/graph/nodes")
    if r.status_code != 200:
        raise HTTPException(status_code=r.status_code, detail=r.text)
    return r.json()


@app.post("/api/nodes")
async def api_add_node(payload: dict):
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(f"{GATEWAY}/graph/nodes", json=payload)
    if r.status_code != 200:
        raise HTTPException(status_code=r.status_code, detail=r.text)
    return r.json()


@app.get("/api/edges")
async def api_list_edges():
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(f"{GATEWAY}/graph/edges")
    if r.status_code != 200:
        raise HTTPException(status_code=r.status_code, detail=r.text)
    return r.json()


@app.post("/api/edges")
async def api_add_edge(payload: dict):
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(f"{GATEWAY}/graph/edges", json=payload)
    if r.status_code != 200:
        raise HTTPException(status_code=r.status_code, detail=r.text)
    return r.json()


@app.post("/api/observations")
async def api_add_observation(payload: dict):
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(f"{GATEWAY}/traffic/observations", json=payload)
    if r.status_code != 200:
        raise HTTPException(status_code=r.status_code, detail=r.text)
    return r.json()


@app.post("/api/rebuild-features")
async def api_rebuild_features():
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(f"{GATEWAY}/features/rebuild")
    if r.status_code != 200:
        raise HTTPException(status_code=r.status_code, detail=r.text)
    return r.json()


@app.post("/api/predict")
async def api_predict(payload: dict):
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(f"{GATEWAY}/predict/route", json=payload)
    if r.status_code != 200:
        raise HTTPException(status_code=r.status_code, detail=r.text)
    return r.json()


# ---------------------------
# Sample data generator
# ---------------------------

@app.post("/api/seed-sample-data")
async def seed_sample_data():
    """
    Creates a small demo dataset:
    - 5 nodes (district names)
    - 6 directed edges (roads) with distances
    - 48 hourly observations per edge (~2 days)
    - rebuilds feature table
    """
    async with httpx.AsyncClient(timeout=60) as client:
        # 1) Create nodes
        nodes = ["Botanica", "Centru", "Buiucani", "Riscani", "Ciocana"]
        node_ids = {}

        # NOTE: If you click seed twice, you will duplicate nodes/edges.
        # For a lab demo it's fine. If you want "reset", we can add a cleanup endpoint.
        for name in nodes:
            r = await client.post(f"{GATEWAY}/graph/nodes", json={"name": name})
            if r.status_code == 200:
                data = r.json()
                node_ids[name] = data["id"]

        # 2) Create edges
        edges = [
            ("Botanica", "Centru", 4.5, "Stefan cel Mare"),
            ("Centru", "Buiucani", 3.2, "Ion Creanga"),
            ("Botanica", "Buiucani", 7.8, "Calea Iesilor"),
            ("Centru", "Riscani", 4.0, "Dacia"),
            ("Riscani", "Ciocana", 3.5, "Mircea cel Batran"),
            ("Buiucani", "Ciocana", 6.1, "Alba Iulia"),
        ]

        edge_ids = []
        for a, b, dist, road in edges:
            if a not in node_ids or b not in node_ids:
                continue
            r = await client.post(f"{GATEWAY}/graph/edges", json={
                "from_node": node_ids[a],
                "to_node": node_ids[b],
                "distance_km": dist,
                "road_name": road
            })
            if r.status_code == 200:
                edge_ids.append(r.json()["id"])

        # 3) Generate observations
        # We create a "rush hour pattern" so predictions look realistic:
        # - morning (7-9) slower
        # - evening (17-19) slower
        # - night faster
        now = datetime.now().replace(minute=0, second=0, microsecond=0)

        def speed_for_hour(hour: int) -> float:
            # Base city speed
            base = 35.0
            if 7 <= hour <= 9:
                base = 18.0
            elif 17 <= hour <= 19:
                base = 20.0
            elif 0 <= hour <= 5:
                base = 45.0
            # add randomness
            return max(8.0, min(60.0, random.gauss(base, 4.0)))

        observations_per_edge = 48  # 2 days hourly

        for edge_id in edge_ids:
            for h in range(observations_per_edge):
                ts = now - timedelta(hours=h)
                speed = speed_for_hour(ts.hour)
                await client.post(f"{GATEWAY}/traffic/observations", json={
                    "edge_id": edge_id,
                    "ts": ts.isoformat(timespec="seconds"),
                    "speed_kmh": round(speed, 1)
                })

        # 4) Rebuild features
        fr = await client.post(f"{GATEWAY}/features/rebuild")
        if fr.status_code != 200:
            raise HTTPException(status_code=fr.status_code, detail=fr.text)

    return {
        "status": "ok",
        "nodes_created": len(node_ids),
        "edges_created": len(edge_ids),
        "observations_per_edge": observations_per_edge,
        "total_observations": len(edge_ids) * observations_per_edge,
        "features_built": True
    }
