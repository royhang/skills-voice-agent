from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from pydantic import BaseModel


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class Settings(BaseModel):
    llm_provider: str = "mock"
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    db_path: str = ".skills_voice_state.db"
    journal_dir: str = "journal_notes"

    @classmethod
    def from_env(cls, env_file: Optional[Path] = None) -> "Settings":
        _load_dotenv(env_file or (Path.cwd() / ".env"))
        return cls(
            llm_provider=os.getenv("SKILLS_VOICE_LLM_PROVIDER", "mock").strip().lower(),
            api_key=os.getenv("SKILLS_VOICE_API_KEY", "").strip(),
            base_url=os.getenv("SKILLS_VOICE_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/"),
            model=os.getenv("SKILLS_VOICE_MODEL", "gpt-4o-mini").strip(),
            db_path=os.getenv("SKILLS_VOICE_DB_PATH", ".skills_voice_state.db").strip(),
            journal_dir=os.getenv("SKILLS_VOICE_JOURNAL_DIR", "journal_notes").strip(),
        )
