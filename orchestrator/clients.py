"""How the orchestrator reaches the children: over HTTP (services) or in-process (evaluation, CLI).

HTTP is used when PARSE_URL / JUDGE_URL / RECORD_URL are set, e.g. http://parse:8001 in Docker Compose.
Every response is validated against the shared schema, so a misbehaving child fails loudly.
"""
import os

import httpx

from common.schemas import AuditRecord, JudgeResult, ParseResult


class HttpChildren:
    def __init__(self, parse_url: str, judge_url: str, record_url: str, timeout: float = 30.0):
        self.urls = {"parse": parse_url, "judge": judge_url, "record": record_url}
        self.http = httpx.Client(timeout=timeout)

    def _post(self, child, path, payload):
        r = self.http.post(f"{self.urls[child]}{path}", json=payload)
        r.raise_for_status()
        return r.json()

    def parse(self, text: str) -> ParseResult:
        return ParseResult(**self._post("parse", "/parse", {"text": text}))

    def judge(self, intent, text, received_at) -> JudgeResult:
        return JudgeResult(**self._post("judge", "/judge", {"intent": intent, "text": text, "received_at": received_at}))

    def record(self, **kw) -> AuditRecord:
        return AuditRecord(**self._post("record", "/record", kw))


def local_children():
    from children.judge.model import Judge
    from children.parse.model import Parser
    from children.record.model import Recorder
    return Parser(), Judge(), Recorder()


def build_checkpoint(**kw):
    from orchestrator.core import Checkpoint
    if os.environ.get("PARSE_URL"):
        c = HttpChildren(os.environ["PARSE_URL"], os.environ["JUDGE_URL"], os.environ["RECORD_URL"])
        parse, judge, record = c.parse, c.judge, c.record
    else:
        parse, judge, record = local_children()
    parent = None
    if os.environ.get("ESCALATE", "human") == "parent":
        from parent.label import label_one  # local Ollama only (parent.client refuses remote hosts)
        parent = label_one
    return Checkpoint(parse=parse, judge=judge, record=record, parent=parent, **kw)
