from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple

from pydantic import BaseModel

from skills_voice_agent.llm import estimate_tokens


class SkillMeta(BaseModel):
    name: str
    description: str
    path: str


class SkillRegistry:
    """Progressive-disclosure SKILL.md loader.

    Only lightweight YAML frontmatter (name + description) is injected into the initial
    system prompt; full instructions are fetched on demand via `activate_skill`.
    """

    def __init__(self, skills_dir: Path) -> None:
        self.skills_dir = skills_dir.resolve()
        self._meta: Dict[str, SkillMeta] = {}
        self._bodies: Dict[str, str] = {}
        self._scan()

    def _parse_frontmatter(self, text: str) -> Tuple[Dict[str, str], str]:
        lines = text.splitlines()
        if not lines or lines[0].strip() != "---":
            return {}, text
        end_idx = None
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                end_idx = idx
                break
        if end_idx is None:
            return {}, text

        meta: Dict[str, str] = {}
        for ln in lines[1:end_idx]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                meta[k.strip()] = v.strip().strip('"').strip("'")
        body = "\n".join(lines[end_idx + 1 :]).strip()
        return meta, body

    def _scan(self) -> None:
        if not self.skills_dir.is_dir():
            return
        for skill_md in sorted(self.skills_dir.glob("*/SKILL.md")):
            raw = skill_md.read_text(encoding="utf-8", errors="replace")
            meta, body = self._parse_frontmatter(raw)
            name = meta.get("name") or skill_md.parent.name
            desc = meta.get("description") or "No description."
            self._meta[name] = SkillMeta(
                name=name,
                description=desc,
                path=skill_md.relative_to(self.skills_dir.parent).as_posix(),
            )
            self._bodies[name] = body

    def list_skills(self) -> List[SkillMeta]:
        return [self._meta[k] for k in sorted(self._meta.keys())]

    def catalog_prompt(self) -> str:
        """Compact skill index placed in the system prompt."""
        lines = ["Available Skills (call `activate_skill` only when relevant):"]
        for m in self.list_skills():
            lines.append(f"- {m.name}: {m.description}")
        return "\n".join(lines)

    def eager_full_prompt(self) -> str:
        """Full concatenated SKILL.md bodies (used as baseline to measure token savings)."""
        return "\n\n".join(self._bodies[k] for k in sorted(self._bodies.keys()))

    def token_savings_stats(self) -> Dict[str, float]:
        catalog_tok = estimate_tokens(self.catalog_prompt())
        eager_tok = estimate_tokens(self.eager_full_prompt())
        saved_pct = round((1.0 - (catalog_tok / max(1, eager_tok))) * 100.0, 1)
        return {
            "catalog_tokens": float(catalog_tok),
            "eager_tokens": float(eager_tok),
            "saved_percent": saved_pct,
        }

    def load_skill_body(self, name: str) -> Optional[str]:
        return self._bodies.get(name)
