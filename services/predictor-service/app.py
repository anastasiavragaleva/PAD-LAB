from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from datetime import datetime
import httpx

GRAPH_URL = "http://graph-service:8011"
FEATURES_URL = "http://feature-service:8013"

# fallback speeds (km/h) if no historical data
DEFAULT_SPEED_KMH = 35.0
MIN_SPEED_KMH = 5.0

app = FastAPI(title="Predictor Service")

class PredictIn(BaseModel):
    from_node: int
    to_node: int
    depart_ts: datetime

@app.get("/health")
def health():
    return {"status": "ok", "service": "predictor-service"}

@app.post("/predict/route")
async def predict_route(req: PredictIn):
    hour = req.depart_ts.hour

    async with httpx.AsyncClient(timeout=15) as client:
        # 1) get route edges from graph-service
        r = await client.get(f"{GRAPH_URL}/graph/route", params={"from_node": req.from_node, "to_node": req.to_node})
        if r.status_code != 200:
            raise HTTPException(status_code=404, detail="Route not found")
        route = r.json()

        total_minutes = 0.0
        enriched_edges = []

        # 2) for each edge, get predicted speed from features
        for e in route["edges"]:
            edge_id = e["edge_id"]
            dist_km = float(e["distance_km"])

            fr = await client.get(f"{FEATURES_URL}/features/edge-speed", params={"edge_id": edge_id, "hour": hour})
            speed = fr.json().get("avg_speed_kmh")

            # fallback if feature missing
            if speed is None:
                speed = DEFAULT_SPEED_KMH

            speed = max(float(speed), MIN_SPEED_KMH)

            # time(hours) = distance / speed
            time_hours = dist_km / speed
            time_minutes = time_hours * 60.0

            total_minutes += time_minutes

            enriched_edges.append({
                **e,
                "predicted_speed_kmh": round(speed, 2),
                "predicted_time_min": round(time_minutes, 2)
            })

    return {
        "from_node": req.from_node,
        "to_node": req.to_node,
        "depart_ts": req.depart_ts.isoformat(),
        "hour_of_day": hour,
        "total_distance_km": round(float(route["total_distance_km"]), 3),
        "predicted_total_time_min": round(total_minutes, 2),
        "edges": enriched_edges
    }
