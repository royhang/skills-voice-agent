from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from skills_voice_agent.config import Settings
from skills_voice_agent.llm import VoiceMockLLMClient
from skills_voice_agent.runtime import VoiceReActRuntime
from skills_voice_agent.server import create_app
from skills_voice_agent.skills import SkillRegistry
from skills_voice_agent.tools import TodoStore, safe_eval_math

SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"


def test_progressive_skills_save_over_half_tokens() -> None:
    reg = SkillRegistry(SKILLS_DIR)
    stats = reg.token_savings_stats()
    assert len(reg.list_skills()) == 4
    assert stats["saved_percent"] >= 50.0


def test_safe_ast_calculator_blocks_code_injection() -> None:
    assert safe_eval_math("(25 + 5) * 4") == 120.0
    with pytest.raises(ValueError):
        safe_eval_math("__import__('os').system('ls')")


def test_sqlite_todo_store_roundtrip(tmp_path: Path) -> None:
    store = TodoStore(tmp_path / "todos.db")
    added = store.add("Practice ReAct loop")
    assert added["done"] is False
    assert store.mark_done(added["id"]) is True
    assert store.list_all()[0]["done"] is True


@pytest.mark.asyncio
async def test_voice_react_runtime_activates_skill_and_calls_tool(tmp_path: Path) -> None:
    rt = VoiceReActRuntime(
        llm=VoiceMockLLMClient(),
        skills_dir=SKILLS_DIR,
        db_path=tmp_path / "rt.db",
        journal_dir=tmp_path / "journal",
    )
    out = await rt.chat("抽查一道 MCP 面试题")
    assert "study-quizzer" in out.activated_skills
    assert out.tools_called == ["activate_skill", "interview_flashcard"]
    assert "JSON-RPC" in out.reply


def test_fastapi_voice_endpoints_and_sse(tmp_path: Path) -> None:
    cfg = Settings(
        llm_provider="mock",
        db_path=str(tmp_path / "api.db"),
        journal_dir=str(tmp_path / "journal"),
    )
    app = create_app(skills_dir=SKILLS_DIR, settings=cfg)
    client = TestClient(app)

    assert client.get("/health").status_code == 200
    assert len(client.get("/api/v1/skills").json()["skills"]) == 4

    chat_res = client.post("/api/v1/chat", json={"message": "帮我计算 (25 + 5) * 4 分钟"})
    assert chat_res.status_code == 200
    assert "120" in chat_res.json()["reply"]

    with client.stream("POST", "/api/v1/chat/stream", json={"message": "帮我加个待办：复习 RAG"}) as s:
        assert s.status_code == 200
        raw = "".join(s.iter_text())
    assert "event: skill" in raw
    assert "event: tool_call" in raw
    assert "event: final" in raw
