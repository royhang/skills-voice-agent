from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncGenerator, Awaitable, Callable, Dict, List, Optional

from pydantic import BaseModel, Field

from skills_voice_agent.llm import BaseLLMClient, Message, ToolCall
from skills_voice_agent.skills import SkillRegistry
from skills_voice_agent.tools import (
    ActivateSkillTool,
    InterviewFlashcardTool,
    ManageTodosTool,
    SafeCalculatorTool,
    TodoStore,
    VoiceToolRegistry,
    WriteJournalTool,
)


class VoiceEvent(BaseModel):
    event_type: str  # skill | tool_call | tool_result | final | error
    data: Dict[str, object] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ChatOutcome(BaseModel):
    reply: str
    activated_skills: List[str] = Field(default_factory=list)
    tools_called: List[str] = Field(default_factory=list)
    total_tokens: int = 0


EventCallback = Callable[[VoiceEvent], Awaitable[None]]


class VoiceReActRuntime:
    """Framework-free asyncio ReAct runtime with Progressive Skill loading & short-term memory."""

    def __init__(
        self,
        llm: BaseLLMClient,
        skills_dir: Path = Path("skills"),
        db_path: Path | str = ".skills_voice_state.db",
        journal_dir: Path | str = "journal_notes",
        max_steps: int = 6,
    ) -> None:
        self.llm = llm
        self.skill_registry = SkillRegistry(skills_dir)
        self.todo_store = TodoStore(db_path)
        self.max_steps = max_steps
        self._short_term_history: List[Message] = []

        self.tools = VoiceToolRegistry()
        self.tools.register(ActivateSkillTool(self.skill_registry))
        self.tools.register(SafeCalculatorTool())
        self.tools.register(ManageTodosTool(self.todo_store))
        self.tools.register(WriteJournalTool(Path(journal_dir)))
        self.tools.register(InterviewFlashcardTool())

        # Stable system prompt prefix for KV Cache friendliness
        self.system_prompt = (
            "You are a concise, voice-ready personal engineering assistant.\n"
            "First call `activate_skill` for the most relevant skill before using domain tools.\n\n"
            + self.skill_registry.catalog_prompt()
        )

    async def chat(
        self,
        user_text: str,
        on_event: Optional[EventCallback] = None,
    ) -> ChatOutcome:
        messages: List[Message] = [
            Message(role="system", content=self.system_prompt),
            *self._short_term_history[-4:],
            Message(role="user", content=user_text),
        ]
        tool_schemas = self.tools.schemas()
        activated: List[str] = []
        called: List[str] = []
        total_tokens = 0

        for _ in range(self.max_steps):
            resp = await self.llm.chat(messages=messages, tools=tool_schemas)
            total_tokens += resp.prompt_tokens + resp.completion_tokens

            if not resp.tool_calls:
                reply = resp.content.strip()
                self._short_term_history.extend(
                    [Message(role="user", content=user_text), Message(role="assistant", content=reply)]
                )
                if len(self._short_term_history) > 8:
                    self._short_term_history = self._short_term_history[-8:]
                if on_event:
                    await on_event(
                        VoiceEvent(
                            event_type="final",
                            data={
                                "reply": reply,
                                "activated_skills": activated,
                                "tools_called": called,
                                "total_tokens": total_tokens,
                            },
                        )
                    )
                return ChatOutcome(
                    reply=reply,
                    activated_skills=activated,
                    tools_called=called,
                    total_tokens=total_tokens,
                )

            messages.append(Message(role="assistant", content=resp.content, tool_calls=resp.tool_calls))

            async def _exec(tc: ToolCall) -> tuple[ToolCall, str]:
                if on_event:
                    await on_event(
                        VoiceEvent(event_type="tool_call", data={"tool": tc.name, "arguments": tc.arguments})
                    )
                out = await self.tools.execute(tc.name, tc.arguments)
                return tc, out

            results = await asyncio.gather(*(_exec(tc) for tc in resp.tool_calls))
            for tc, out in results:
                called.append(tc.name)
                if tc.name == "activate_skill":
                    skill_name = str(tc.arguments.get("skill_name", ""))
                    if skill_name:
                        activated.append(skill_name)
                    if on_event:
                        await on_event(VoiceEvent(event_type="skill", data={"skill_name": skill_name}))
                if on_event:
                    await on_event(VoiceEvent(event_type="tool_result", data={"tool": tc.name, "output": out[:200]}))
                messages.append(Message(role="tool", name=tc.name, tool_call_id=tc.id, content=out))

        fallback = "Reached max tool steps; please rephrase your request."
        return ChatOutcome(reply=fallback, activated_skills=activated, tools_called=called, total_tokens=total_tokens)

    async def stream(self, user_text: str) -> AsyncGenerator[VoiceEvent, None]:
        queue: asyncio.Queue[Optional[VoiceEvent]] = asyncio.Queue()

        async def _push(ev: VoiceEvent) -> None:
            await queue.put(ev)

        async def _run() -> None:
            try:
                await self.chat(user_text, on_event=_push)
            except Exception as exc:
                await queue.put(VoiceEvent(event_type="error", data={"error": str(exc)}))
            finally:
                await queue.put(None)

        t = asyncio.create_task(_run())
        try:
            while True:
                ev = await queue.get()
                if ev is None:
                    break
                yield ev
        finally:
            await t
