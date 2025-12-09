from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI(
    title="Telemetry Middleware",
    version="0.1.0",
    description="Receives Jira and GitLab webhooks for workflow observability.",
)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/webhook/jira")
async def jira_webhook(request: Request):
    payload = await request.json()
    # TODO (later): extract TE key, compute TraceID = MD5(JiraKey), create OTel spans
    print("Received Jira webhook:", payload)
    return JSONResponse({"status": "accepted"})


@app.post("/webhook/gitlab")
async def gitlab_webhook(request: Request):
    payload = await request.json()
    # TODO (later): extract branch / pipeline info, correlate using TE key
    print("Received GitLab webhook:", payload)
    return JSONResponse({"status": "accepted"})
