from __future__ import annotations

import asyncio
import json
import re
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

import httpx
from pydantic import BaseModel, Field


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)


class Message(BaseModel):
    role: str
    content: str = ""
    name: Optional[str] = None
    tool_call_id: Optional[str] = None
    tool_calls: List[ToolCall] = Field(default_factory=list)

    def to_openai_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"role": self.role, "content": self.content}
        if self.name:
            payload["name"] = self.name
        if self.tool_call_id:
            payload["tool_call_id"] = self.tool_call_id
        if self.tool_calls:
            payload["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": json.dumps(tc.arguments, ensure_ascii=False)},
                }
                for tc in self.tool_calls
            ]
        return payload


class LLMResponse(BaseModel):
    content: str = ""
    tool_calls: List[ToolCall] = Field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0


def estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 2) // 3) if text else 0


class BaseLLMClient(ABC):
    @abstractmethod
    async def chat(
        self,
        messages: List[Message],
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> LLMResponse:
        raise NotImplementedError


class OpenAICompatibleClient(BaseLLMClient):
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o-mini",
        timeout_seconds: float = 45.0,
    ) -> None:
        if not api_key:
            raise ValueError("SKILLS_VOICE_API_KEY is required when provider=openai")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds

    async def chat(
        self,
        messages: List[Message],
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> LLMResponse:
        body: Dict[str, Any] = {
            "model": self.model,
            "messages": [m.to_openai_dict() for m in messages],
            "temperature": 0.2,
        }
        if tools:
            body["tools"] = sorted(tools, key=lambda t: t.get("function", {}).get("name", ""))
            body["tool_choice"] = "auto"

        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    resp = await client.post(f"{self.base_url}/chat/completions", headers=headers, json=body)
                    resp.raise_for_status()
                    data = resp.json()
                break
            except (httpx.HTTPError, ValueError):
                if attempt == 2:
                    raise
                await asyncio.sleep(0.5 * (2**attempt))

        msg = data["choices"][0]["message"]
        tcs: List[ToolCall] = []
        for idx, raw in enumerate(msg.get("tool_calls") or []):
            fn = raw.get("function", {})
            raw_args = fn.get("arguments", "{}")
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                args = {}
            tcs.append(ToolCall(id=raw.get("id", f"call_{idx}"), name=fn.get("name", ""), arguments=args))

        usage = data.get("usage") or {}
        return LLMResponse(
            content=msg.get("content") or "",
            tool_calls=tcs,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
        )


class VoiceMockLLMClient(BaseLLMClient):
    """Deterministic Voice/Skill-aware ReAct simulator demonstrating progressive SKILL.md activation."""

    def __init__(self) -> None:
        self._step = 0

    async def chat(
        self,
        messages: List[Message],
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> LLMResponse:
        _ = tools
        self._step += 1
        user_msgs = [m.content for m in messages if m.role == "user"]
        last_user = user_msgs[-1] if user_msgs else ""
        tool_msgs = [m for m in messages if m.role == "tool"]
        called = [m.name or "" for m in tool_msgs]
        low = last_user.lower()

        p_tok = sum(estimate_tokens(m.content) for m in messages)

        # Turn 1: Progressively activate the matching SKILL.md before running concrete tools
        if not tool_msgs:
            if any(k in low for k in ["面试", "quiz", "flashcard", "抽查", "mcp", "rag", "react"]):
                return LLMResponse(
                    tool_calls=[ToolCall(id=f"c_{self._step}", name="activate_skill", arguments={"skill_name": "study-quizzer"})],
                    prompt_tokens=p_tok,
                    completion_tokens=20,
                )
            if any(k in low for k in ["番茄", "pomodoro", "专注", "计算", "分钟", "*"]):
                return LLMResponse(
                    tool_calls=[ToolCall(id=f"c_{self._step}", name="activate_skill", arguments={"skill_name": "pomodoro-coach"})],
                    prompt_tokens=p_tok,
                    completion_tokens=20,
                )
            if any(k in low for k in ["日记", "journal", "复盘", "笔记", "记录"]):
                return LLMResponse(
                    tool_calls=[ToolCall(id=f"c_{self._step}", name="activate_skill", arguments={"skill_name": "daily-journal"})],
                    prompt_tokens=p_tok,
                    completion_tokens=20,
                )
            return LLMResponse(
                tool_calls=[ToolCall(id=f"c_{self._step}", name="activate_skill", arguments={"skill_name": "task-planner"})],
                prompt_tokens=p_tok,
                completion_tokens=20,
            )

        # Turn 2: Execute domain tool instructed by the newly activated SKILL.md
        if called == ["activate_skill"]:
            if any(k in low for k in ["面试", "quiz", "flashcard", "抽查", "mcp", "rag", "react"]):
                topic = "mcp" if "mcp" in low else ("rag" if "rag" in low else "react")
                return LLMResponse(
                    tool_calls=[ToolCall(id=f"c_{self._step}", name="interview_flashcard", arguments={"topic": topic})],
                    prompt_tokens=p_tok,
                    completion_tokens=20,
                )
            if any(k in low for k in ["番茄", "pomodoro", "专注", "计算", "分钟", "*"]):
                expr_match = re.search(r"([0-9+\-*/().\s]{3,})", last_user)
                expr = expr_match.group(1).strip() if expr_match else "(25 + 5) * 4"
                return LLMResponse(
                    tool_calls=[ToolCall(id=f"c_{self._step}", name="safe_calculator", arguments={"expression": expr})],
                    prompt_tokens=p_tok,
                    completion_tokens=20,
                )
            if any(k in low for k in ["日记", "journal", "复盘", "笔记", "记录"]):
                return LLMResponse(
                    tool_calls=[
                        ToolCall(
                            id=f"c_{self._step}",
                            name="write_journal",
                            arguments={"title": "Agent 学习复盘", "content": last_user},
                        )
                    ],
                    prompt_tokens=p_tok,
                    completion_tokens=24,
                )
            action = "list" if any(k in low for k in ["查看", "list", "有哪些", "待办列表"]) else "add"
            args = {"action": action} if action == "list" else {"action": "add", "title": last_user[:60]}
            return LLMResponse(
                tool_calls=[ToolCall(id=f"c_{self._step}", name="manage_todos", arguments=args)],
                prompt_tokens=p_tok,
                completion_tokens=20,
            )

        # Turn 3: Spoken-friendly final reply
        last_obs = tool_msgs[-1].content
        reply = f"已完成操作。\n{last_obs}"
        return LLMResponse(content=reply, prompt_tokens=p_tok, completion_tokens=estimate_tokens(reply))
