from __future__ import annotations

import ast
import operator
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Type

from pydantic import BaseModel, Field, ValidationError

from skills_voice_agent.skills import SkillRegistry


_SAFE_BIN_OPS: Dict[type, Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_SAFE_UNARY_OPS: Dict[type, Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def safe_eval_math(expression: str) -> float:
    """Evaluate arithmetic expressions via strict AST allowlist (blocks calls/imports/attributes)."""
    node = ast.parse(expression.strip(), mode="eval")

    def _eval(cur: ast.AST) -> float:
        if isinstance(cur, ast.Expression):
            return _eval(cur.body)
        if isinstance(cur, ast.Constant) and isinstance(cur.value, (int, float)):
            return float(cur.value)
        if isinstance(cur, ast.BinOp) and type(cur.op) in _SAFE_BIN_OPS:
            right = _eval(cur.right)
            if isinstance(cur.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise ValueError("Division by zero is not allowed.")
            return _SAFE_BIN_OPS[type(cur.op)](_eval(cur.left), right)
        if isinstance(cur, ast.UnaryOp) and type(cur.op) in _SAFE_UNARY_OPS:
            return _SAFE_UNARY_OPS[type(cur.op)](_eval(cur.operand))
        raise ValueError(f"Unsupported or unsafe AST node: {type(cur).__name__}")

    return _eval(node)


class TodoStore:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS todos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def add(self, title: str) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("INSERT INTO todos (title, done, created_at) VALUES (?, 0, ?)", (title, now))
            conn.commit()
            return {"id": cur.lastrowid, "title": title, "done": False}

    def list_all(self) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute("SELECT id, title, done, created_at FROM todos ORDER BY id DESC").fetchall()
        return [{"id": r[0], "title": r[1], "done": bool(r[2]), "created_at": r[3]} for r in rows]

    def mark_done(self, todo_id: int) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("UPDATE todos SET done = 1 WHERE id = ?", (todo_id,))
            conn.commit()
            return cur.rowcount > 0


class BaseTool:
    name: str
    description: str
    args_schema: Type[BaseModel]

    def openai_schema(self) -> Dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.args_schema.model_json_schema(),
            },
        }

    async def run(self, args: BaseModel) -> str:
        raise NotImplementedError


class ActivateSkillArgs(BaseModel):
    skill_name: str = Field(..., min_length=1)


class ActivateSkillTool(BaseTool):
    name = "activate_skill"
    description = "Load the full instructions of a skill by name on demand (Progressive Disclosure)."
    args_schema = ActivateSkillArgs

    def __init__(self, skills: SkillRegistry) -> None:
        self.skills = skills

    async def run(self, args: ActivateSkillArgs) -> str:  # type: ignore[override]
        body = self.skills.load_skill_body(args.skill_name)
        if body is None:
            names = [s.name for s in self.skills.list_skills()]
            return f"Unknown skill '{args.skill_name}'. Available: {names}"
        return f"[Skill '{args.skill_name}' Activated]\n{body}"


class CalcArgs(BaseModel):
    expression: str = Field(..., min_length=1, description="Safe arithmetic expression e.g. '(25 + 5) * 4'")


class SafeCalculatorTool(BaseTool):
    name = "safe_calculator"
    description = "Safely evaluate arithmetic expressions using an AST allowlist."
    args_schema = CalcArgs

    async def run(self, args: CalcArgs) -> str:  # type: ignore[override]
        try:
            val = safe_eval_math(args.expression)
            if val.is_integer():
                return f"计算结果: {args.expression} = {int(val)}"
            return f"计算结果: {args.expression} = {round(val, 4)}"
        except Exception as exc:
            return f"[Calculator Error] {exc}"


class TodoArgs(BaseModel):
    action: str = Field(..., description="add | list | done")
    title: str = Field(default="")
    todo_id: Optional[int] = Field(default=None)


class ManageTodosTool(BaseTool):
    name = "manage_todos"
    description = "Add, list, or mark persistent SQLite todo items complete."
    args_schema = TodoArgs

    def __init__(self, store: TodoStore) -> None:
        self.store = store

    async def run(self, args: TodoArgs) -> str:  # type: ignore[override]
        act = args.action.lower().strip()
        if act == "add":
            item = self.store.add(args.title or "Untitled Task")
            return f"已添加待办 #{item['id']}: {item['title']}"
        if act == "done" and args.todo_id is not None:
            ok = self.store.mark_done(args.todo_id)
            return f"待办 #{args.todo_id} 已完成" if ok else f"未找到待办 #{args.todo_id}"
        items = self.store.list_all()
        if not items:
            return "当前没有待办事项。"
        return "\n".join(f"#{'[x]' if i['done'] else '[ ]'} #{i['id']} {i['title']}" for i in items)


class JournalArgs(BaseModel):
    title: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)


class WriteJournalTool(BaseTool):
    name = "write_journal"
    description = "Append a dated Markdown study journal entry."
    args_schema = JournalArgs

    def __init__(self, journal_dir: Path) -> None:
        self.journal_dir = journal_dir.resolve()

    async def run(self, args: JournalArgs) -> str:  # type: ignore[override]
        self.journal_dir.mkdir(parents=True, exist_ok=True)
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        target = self.journal_dir / f"{day}.md"
        ts = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
        entry = f"\n## [{ts}] {args.title}\n{args.content}\n"
        with target.open("a", encoding="utf-8") as fh:
            fh.write(entry)
        return f"已写入学习笔记: {target.name}"


class FlashcardArgs(BaseModel):
    topic: str = Field(default="react", description="react | rag | mcp | context | memory")


class InterviewFlashcardTool(BaseTool):
    name = "interview_flashcard"
    description = "Fetch an Agent engineering interview question and crisp reference answer."
    args_schema = FlashcardArgs

    CARDS: Dict[str, str] = {
        "react": "Q: 不用框架如何实现防死循环的 ReAct Loop？\nA: 1) 循环发送 messages+tools；2) 解析 tool_calls 并用 Pydantic 校验后回填 tool message；3) 设置 max_steps、超时熔断与上下文裁剪。",
        "rag": "Q: 为什么代码检索要用 Hybrid RAG + Rerank？\nA: 1) 精确符号靠 BM25，语义描述靠向量；2) RRF 融合量纲；3) Rerank 对齐具体函数签名。",
        "mcp": "Q: MCP 与普通 Function Calling 有何区别？\nA: MCP 通过 JSON-RPC 2.0 解耦工具服务端与宿主，跨客户端复用；Function Calling 适合进程内低延迟调用。",
        "context": "Q: 如何治理 Context Rot 与提升 KV Cache 命中率？\nA: 保持 System Prompt 与排序后的 Tool Schema 前缀不变，对超长工具输出做头尾截断与滚动摘要。",
        "memory": "Q: Agent 长短期记忆如何设计？\nA: 短期用滑动窗口保近期轮次，长期用 SQLite/向量库按 namespace 持久化经验并检索召回。",
    }

    async def run(self, args: FlashcardArgs) -> str:  # type: ignore[override]
        return self.CARDS.get(args.topic.lower().strip(), self.CARDS["react"])


class VoiceToolRegistry:
    def __init__(self) -> None:
        self._tools: Dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        self._tools[tool.name] = tool

    def schemas(self) -> List[Dict[str, Any]]:
        return [self._tools[k].openai_schema() for k in sorted(self._tools.keys())]

    async def execute(self, name: str, raw_args: Dict[str, Any]) -> str:
        tool = self._tools.get(name)
        if tool is None:
            return f"Unknown tool '{name}'"
        try:
            validated = tool.args_schema.model_validate(raw_args)
        except ValidationError as exc:
            return f"Validation error for '{name}': {exc.errors()}"
        return await tool.run(validated)
