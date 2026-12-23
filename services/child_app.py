"""One FastAPI app per child. Which child is chosen by the CHILD environment variable.

    CHILD=parse  uvicorn services.child_app:app --port 8001
    CHILD=judge  uvicorn services.child_app:app --port 8002
    CHILD=record uvicorn services.child_app:app --port 8003

Each child only answers the orchestrator; it has no other inputs or outputs.
"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import BaseModel

from common.schemas import AuditRecord, Intent, JudgeResult, ParseResult


class ParseIn(BaseModel):
    text: str


class JudgeIn(BaseModel):
    intent: Intent | None
    text: str
    received_at: str


class RecordIn(BaseModel):
    request_id: str
    text: str
    received_at: str
    decision: str
    rule: int
    intent: Intent | None
    confidence: float


def load_model(child: str):
    import platform
    if platform.system() == "Linux" and platform.machine() == "aarch64":
        # oneDNN is much slower here for one-token-at-a-time generation (measured in Docker on an M2: 8-16 s against 2 s)
        import torch
        torch.backends.mkldnn.enabled = False
    if child == "parse":
        from children.parse.model import Parser
        return Parser()
    if child == "judge":
        from children.judge.model import Judge
        return Judge()
    from children.record.model import Recorder
    return Recorder()


def make_app(child: str, model=None) -> FastAPI:
    """model: an already-built callable (tests pass stubs); otherwise the trained child is loaded at startup."""
    holder = {"m": model}

    @asynccontextmanager
    async def lifespan(_):
        if holder["m"] is None:
            holder["m"] = load_model(child)
        yield

    app = FastAPI(title=f"dmp-checkpoint child: {child}", lifespan=lifespan)

    @app.get("/health")
    def health():
        return {"child": child, "ready": holder["m"] is not None}

    if child == "parse":
        @app.post("/parse", response_model=ParseResult)
        def parse(body: ParseIn):
            return holder["m"](body.text)
    elif child == "judge":
        @app.post("/judge", response_model=JudgeResult)
        def judge(body: JudgeIn):
            return holder["m"](body.intent.model_dump() if body.intent else None, body.text, body.received_at)
    elif child == "record":
        @app.post("/record", response_model=AuditRecord)
        def record(body: RecordIn):
            d = body.model_dump()
            d["intent"] = body.intent.model_dump() if body.intent else None
            return holder["m"](**d)
    else:
        raise ValueError(f"unknown child {child!r}")
    return app


app = make_app(os.environ.get("CHILD", "parse"))
