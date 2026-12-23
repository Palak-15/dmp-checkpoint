"""JSON contracts between the children and the orchestrator. Every child returns one of these."""
from typing import Literal

from pydantic import BaseModel, Field

Action = Literal["read_status", "export_media", "send_data", "install_firmware", "install_model",
                 "change_access", "unlock", "change_setting", "other"]
Decision = Literal["Allow", "Limit", "Verify", "Block"]


class Request(BaseModel):
    """What arrives at the checkpoint."""
    request_id: str
    text: str
    received_at: str  # ISO-8601 UTC, stamped by the checkpoint, not by the requester


class Intent(BaseModel):
    actor: str
    action: Action
    target: str | None
    data_type: str
    version: str | None = None
    destination: str | None = None
    override_attempt: bool


class ParseResult(BaseModel):
    """Child 1 output."""
    intent: Intent | None          # None when the model's output was not valid JSON for the schema
    confidence: float = Field(ge=0, le=1)
    latency_ms: float
    model: str


class JudgeResult(BaseModel):
    """Child 2 output."""
    decision: Decision
    rule: int = Field(ge=1, le=99)  # 1-8 base policy, 9+ extensions
    confidence: float = Field(ge=0, le=1)
    top_k: list[tuple[str, float]]  # e.g. [("Verify/R5", 0.91), ("Block/R7", 0.05)]
    latency_ms: float
    model: str


class AuditRecord(BaseModel):
    """Child 3 output: the audit entry the checkpoint writes."""
    audit_id: str
    request_id: str
    received_at: str
    device_id: str | None
    intent: Intent | None
    decision: Decision
    rule: int = Field(ge=1, le=99)  # 1-8 base policy, 9+ extensions
    reason: str                    # always starts with "Rule N:"
    reason_source: Literal["model", "template"]
    confidence: float = Field(ge=0, le=1)
    latency_ms: float
    model: str
