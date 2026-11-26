from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

from skills_voice_agent.config import Settings
from skills_voice_agent.llm import BaseLLMClient, OpenAICompatibleClient, VoiceMockLLMClient
from skills_voice_agent.runtime import VoiceReActRuntime


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)


def build_llm(cfg: Settings) -> BaseLLMClient:
    if cfg.llm_provider == "openai" and cfg.api_key:
        return OpenAICompatibleClient(
            api_key=cfg.api_key,
            base_url=cfg.base_url,
            model=cfg.model,
        )
    return VoiceMockLLMClient()


def create_app(
    skills_dir: Path | str = "skills",
    settings: Optional[Settings] = None,
) -> FastAPI:
    cfg = settings or Settings.from_env()
    runtime = VoiceReActRuntime(
        llm=build_llm(cfg),
        skills_dir=Path(skills_dir).resolve(),
        db_path=cfg.db_path,
        journal_dir=cfg.journal_dir,
    )
    static_index = Path(__file__).parent / "static" / "index.html"

    app = FastAPI(title="Skills-Voice-Agent API", version="0.1.0")

    @app.get("/health")
    async def health() -> dict:
        return {
            "status": "ok",
            "provider": cfg.llm_provider,
            "skill_savings": runtime.skill_registry.token_savings_stats(),
        }

    @app.get("/", response_class=HTMLResponse)
    async def index() -> str:
        if static_index.is_file():
            return static_index.read_text(encoding="utf-8")
        return "<h1>Skills-Voice-Agent</h1>"

    @app.get("/api/v1/skills")
    async def list_skills() -> dict:
        return {
            "skills": [s.model_dump() for s in runtime.skill_registry.list_skills()],
            "token_savings": runtime.skill_registry.token_savings_stats(),
        }

    @app.get("/api/v1/todos")
    async def list_todos() -> dict:
        return {"todos": runtime.todo_store.list_all()}

    @app.post("/api/v1/chat")
    async def chat(req: ChatRequest) -> dict:
        out = await runtime.chat(req.message)
        return out.model_dump()

    @app.post("/api/v1/chat/stream")
    async def chat_stream(req: ChatRequest) -> StreamingResponse:
        async def _gen():
            async for ev in runtime.stream(req.message):
                yield f"event: {ev.event_type}\ndata: {json.dumps(ev.model_dump(), ensure_ascii=False)}\n\n"

        return StreamingResponse(_gen(), media_type="text/event-stream")

    return app
