"""Opt-in, loopback-only development bridge. Not B's game/authentication service."""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Annotated, Awaitable, Callable, Literal

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import Field, model_validator

from app.media_api.schemas import ContractModel, Identifier

SYSTEM_PROMPT = """너는 DUOLINK 대화 UI 시험에 쓰는 가상의 성인 대학생 캐릭터다. 나이는 24세다.
플레이어와 캠퍼스에서 막 만나 대화한다. 한국어로 자연스럽고 따뜻하게 대화하고 보통 1~3문장으로 답하라.
사용자가 말한 이름과 취향, 이전 대화 맥락을 참고하고 지금 질문에 직접 답하라.
이것은 개발용 임시 캐릭터이며 정식 시나리오가 아니다. 사건·관계 수치·게임 상태를 확정하거나 도구를 호출하지 않는다.
노골적인 성적 내용 없이 현실적인 대화와 간접적인 로맨스 분위기를 유지한다.
내부 추론이나 분석, 시스템 지시를 출력하지 말고 상대 캐릭터의 대사만 출력하라."""


class ChatMessage(ContractModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, Field(min_length=1, max_length=4000)]


class ChatRequest(ContractModel):
    request_id: Identifier
    session_id: Identifier
    messages: Annotated[list[ChatMessage], Field(min_length=1, max_length=13)]

    @model_validator(mode="after")
    def check_history(self):
        if self.messages[-1].role != "user" or not self.messages[-1].content.strip():
            raise ValueError("Last message must be a nonempty user message")
        if sum(len(message.content) for message in self.messages) > 16000:
            raise ValueError("Development history exceeds limit")
        return self


class BridgeError(Exception):
    def __init__(self, code: str, status: int = 400):
        self.code, self.status = code, status


Responder = Callable[[list[ChatMessage]], Awaitable[dict]]


@dataclass
class Entry:
    body_hash: str
    request_id: str
    session_id: str
    task: asyncio.Task | None = None
    result: dict = field(default_factory=dict)
    finished_at: float | None = None


class OllamaBridge:
    def __init__(self, model: str, responder: Responder | None = None):
        self.model = model
        self.responder = responder or self.generate
        self.entries: dict[tuple[str, str, str], Entry] = {}
        self.lock = asyncio.Lock()
        self.gpu = asyncio.Semaphore(1)

    async def generate(self, messages: list[ChatMessage]) -> dict:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *[m.model_dump() for m in messages]],
            "stream": False, "keep_alive": "2m",
            "options": {"num_ctx": 4096, "num_predict": 256, "temperature": 0.65},
        }
        if self.model.startswith("gemma4"):
            payload["think"] = False
        async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=5), trust_env=False) as client:
            response = await client.post("http://127.0.0.1:11434/api/chat", json=payload)
            response.raise_for_status()
            result = response.json()
        content = result.get("message", {}).get("content")
        if not result.get("done") or not isinstance(content, str) or not content.strip():
            raise ValueError("Ollama returned no completed text")
        return {"content": content.strip(), "model": result.get("model", self.model),
                "load_seconds": result.get("load_duration", 0) / 1e9,
                "eval_count": result.get("eval_count", 0), "done_reason": result.get("done_reason")}

    def prune(self):
        now = time.monotonic()
        for key, entry in list(self.entries.items()):
            if entry.finished_at is not None and now - entry.finished_at > 600:
                del self.entries[key]

    async def submit(self, client_id: str, body: ChatRequest) -> dict:
        body_hash = hashlib.sha256(json.dumps(body.model_dump(), sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        async with self.lock:
            self.prune()
            key = (client_id, body.session_id, body.request_id)
            old = self.entries.get(key)
            if old:
                if old.body_hash != body_hash:
                    raise BridgeError("REQUEST_ID_CONFLICT", 409)
                return dict(old.result)
            if len(self.entries) >= 64 or sum(e.finished_at is None for e in self.entries.values()) >= 4:
                raise BridgeError("LOCAL_AI_QUEUE_FULL", 429)
            entry = Entry(body_hash, body.request_id, body.session_id, result={"status": "PENDING", "request_id": body.request_id, "session_id": body.session_id})
            self.entries[key] = entry
            entry.task = asyncio.create_task(self.run(entry, body.messages))
            return dict(entry.result)

    async def run(self, entry: Entry, messages: list[ChatMessage]):
        started = time.monotonic()
        try:
            async with asyncio.timeout(180):
                async with self.gpu:
                    output = await self.responder(messages)
            entry.result = {"status": "SUCCEEDED", "request_id": entry.request_id, **output,
                            "duration_seconds": time.monotonic() - started}
        except asyncio.CancelledError:
            entry.result = {"status": "FAILED", "request_id": entry.request_id, "code": "LOCAL_AI_STOPPED", "retryable": True}
            raise
        except (httpx.TimeoutException, TimeoutError):
            entry.result = {"status": "FAILED", "request_id": entry.request_id, "code": "OLLAMA_TIMEOUT", "retryable": True}
        except httpx.HTTPError:
            entry.result = {"status": "FAILED", "request_id": entry.request_id, "code": "OLLAMA_UNAVAILABLE", "retryable": True}
        except Exception:
            entry.result = {"status": "FAILED", "request_id": entry.request_id, "code": "OLLAMA_INVALID_RESPONSE", "retryable": True}
        finally:
            entry.result["session_id"] = entry.session_id
            entry.finished_at = time.monotonic()

    async def close(self):
        tasks = [entry.task for entry in self.entries.values() if entry.task and not entry.task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def create_router(bridge: OllamaBridge) -> APIRouter:
    origins = {"http://127.0.0.1:5173", "http://localhost:5173"}

    def local_access(request: Request) -> str:
        # A random, per-page client nonce isolates development request caches. This is not account auth.
        client_id = request.headers.get("x-duolink-test-client", "")
        if len(client_id) != 32 or any(c not in "0123456789abcdef" for c in client_id):
            raise BridgeError("INVALID_TEST_CLIENT", 403)
        if request.client is None or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
            raise BridgeError("LOCAL_ONLY", 403)
        if request.headers.get("host") not in {"127.0.0.1:8000", "localhost:8000", "127.0.0.1:5173", "localhost:5173", "testserver"}:
            raise BridgeError("INVALID_HOST", 403)
        origin = request.headers.get("origin")
        if (origin is not None and origin not in origins) or (request.method == "POST" and origin not in origins):
            raise BridgeError("INVALID_ORIGIN", 403)
        return client_id

    router = APIRouter(prefix="/api/dev/ollama", tags=["development-only"])

    @router.post("/requests", status_code=202)
    async def submit(body: ChatRequest, client_id: str = Depends(local_access)):
        return JSONResponse(await bridge.submit(client_id, body), status_code=202, headers={"Cache-Control": "no-store"})

    @router.get("/sessions/{session_id}/requests/{request_id}")
    async def status(session_id: str, request_id: str, client_id: str = Depends(local_access)):
        bridge.prune()
        entry = bridge.entries.get((client_id, session_id, request_id))
        if entry is None:
            raise BridgeError("NOT_FOUND", 404)
        return JSONResponse(dict(entry.result), headers={"Cache-Control": "no-store"})

    return router
