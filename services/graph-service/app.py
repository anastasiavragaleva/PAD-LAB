from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import psycopg
import os
import heapq

POSTGRES_USER = os.getenv("POSTGRES_USER", "lucky")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "lucky")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "postgres")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")

DB_NAME = "graph_db"
DSN = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{DB_NAME}"

app = FastAPI(title="Graph Service")

class NodeIn(BaseModel):
    name: str

class EdgeIn(BaseModel):
    from_node: int
    to_node: int
    distance_km: float
    road_name: str | None = None

def init_db():
    with psycopg.connect(DSN) as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS nodes (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL
        );
        """)
        conn.execute("""
        CREATE TABLE IF NOT EXISTS edges (
            id SERIAL PRIMARY KEY,
            from_node INT NOT NULL,
            to_node INT NOT NULL,
            distance_km DOUBLE PRECISION NOT NULL,
            road_name TEXT,
            FOREIGN KEY(from_node) REFERENCES nodes(id),
            FOREIGN KEY(to_node) REFERENCES nodes(id)
        );
        """)
        conn.commit()

@app.on_event("startup")
def startup():
    init_db()

@app.get("/health")
def health():
    return {"status": "ok", "service": "graph-service"}

@app.post("/graph/nodes")
def add_node(n: NodeIn):
    with psycopg.connect(DSN) as conn:
        cur = conn.execute("INSERT INTO nodes(name) VALUES (%s) RETURNING id, name", (n.name,))
        row = cur.fetchone()
        conn.commit()
    return {"id": row[0], "name": row[1]}

@app.get("/graph/nodes")
def list_nodes():
    with psycopg.connect(DSN) as conn:
        cur = conn.execute("SELECT id, name FROM nodes ORDER BY id")
        rows = cur.fetchall()
    return [{"id": r[0], "name": r[1]} for r in rows]

@app.post("/graph/edges")
def add_edge(e: EdgeIn):
    with psycopg.connect(DSN) as conn:
        cur = conn.execute("""
            INSERT INTO edges(from_node, to_node, distance_km, road_name)
            VALUES (%s, %s, %s, %s)
            RETURNING id, from_node, to_node, distance_km, road_name
        """, (e.from_node, e.to_node, e.distance_km, e.road_name))
        row = cur.fetchone()
        conn.commit()
    return {"id": row[0], "from_node": row[1], "to_node": row[2], "distance_km": row[3], "road_name": row[4]}

@app.get("/graph/edges")
def list_edges():
    with psycopg.connect(DSN) as conn:
        cur = conn.execute("SELECT id, from_node, to_node, distance_km, road_name FROM edges ORDER BY id")
        rows = cur.fetchall()
    return [{"id": r[0], "from_node": r[1], "to_node": r[2], "distance_km": r[3], "road_name": r[4]} for r in rows]

@app.get("/graph/route")
def route(from_node: int, to_node: int):
    # Dijkstra by distance (simple & perfect for lab)
    with psycopg.connect(DSN) as conn:
        cur = conn.execute("SELECT id, from_node, to_node, distance_km, road_name FROM edges")
        edges = cur.fetchall()

    adj = {}
    for edge_id, a, b, dist, road in edges:
        adj.setdefault(a, []).append((b, dist, edge_id, road))

    if from_node not in adj and from_node != to_node:
        raise HTTPException(status_code=404, detail="No outgoing edges from start node")

    INF = 10**18
    dist_map = {}
    prev = {}
    pq = [(0.0, from_node)]
    dist_map[from_node] = 0.0

    while pq:
        d, u = heapq.heappop(pq)
        if u == to_node:
            break
        if d != dist_map.get(u, INF):
            continue
        for v, w, edge_id, road in adj.get(u, []):
            nd = d + w
            if nd < dist_map.get(v, INF):
                dist_map[v] = nd
                prev[v] = (u, edge_id, w, road)
                heapq.heappush(pq, (nd, v))

    if to_node not in dist_map:
        raise HTTPException(status_code=404, detail="No route found")

    # reconstruct edges
    path_edges = []
    cur_node = to_node
    while cur_node != from_node:
        u, edge_id, w, road = prev[cur_node]
        path_edges.append({"edge_id": edge_id, "from_node": u, "to_node": cur_node, "distance_km": w, "road_name": road})
        cur_node = u
    path_edges.reverse()

    return {
        "from_node": from_node,
        "to_node": to_node,
        "total_distance_km": dist_map[to_node],
        "edges": path_edges
    }
