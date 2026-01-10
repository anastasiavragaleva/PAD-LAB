from fastapi import FastAPI, Request, Response
import httpx

app = FastAPI(title="Lucky Traffic API Gateway")

ROUTES = {
    "/graph": "http://graph-service:8011",
    "/traffic": "http://traffic-data-service:8012",
    "/features": "http://feature-service:8013",
    "/predict": "http://predictor-service:8014",
}

@app.get("/health")
def health():
    return {"status": "ok", "service": "api-gateway"}

@app.api_route("/{full_path:path}", methods=["GET","POST","PUT","PATCH","DELETE"])
async def proxy(full_path: str, request: Request):
    path = "/" + full_path

    target = None
    for prefix, base in ROUTES.items():
        if path.startswith(prefix):
            target = base
            break

    if not target:
        return Response(content="Not Found", status_code=404)

    url = target + path
    headers = dict(request.headers)
    headers.pop("host", None)

    body = await request.body()

    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.request(
            request.method,
            url,
            params=request.query_params,
            content=body,
            headers=headers,
        )

    return Response(content=r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))
