"""Orchestrator HTTP API.

    uvicorn orchestrator.app:app --port 8000

POST /check   {"text": "...", "request_id": optional}  -> CheckResponse
GET  /queue   open items in the human review queue
GET  /audit   last audit entries;  GET /audit/verify  re-checks the hash chain
"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import BaseModel

from orchestrator.clients import build_checkpoint
from orchestrator.core import CheckResponse

cp = None


@asynccontextmanager
async def lifespan(_):
    global cp
    cp = build_checkpoint()
    yield


app = FastAPI(title="DMP governance checkpoint", lifespan=lifespan)
# Only for replaying datasets in evaluation: production stamps the time itself.
TRUST_CLIENT_TIME = os.environ.get("TRUST_CLIENT_TIME") == "1"


class CheckIn(BaseModel):
    text: str
    request_id: str | None = None
    received_at: str | None = None


@app.get("/health")
def health():
    return {"ready": cp is not None, "thresholds": vars(cp.thresholds) if cp else None,
            "escalate_to": cp.escalate_to if cp else None}


@app.post("/check", response_model=CheckResponse)
def check(body: CheckIn):
    return cp.check(body.text, body.request_id, body.received_at if TRUST_CLIENT_TIME else None)


@app.get("/queue")
def queue():
    return cp.queue.items()


@app.get("/audit")
def audit(n: int = 20):
    return cp.audit_log.tail(n)


@app.get("/audit/verify")
def audit_verify():
    ok, n = cp.audit_log.verify()
    return {"ok": ok, "entries_or_first_bad": n}
