from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

import uvicorn

from skills_voice_agent.config import Settings
from skills_voice_agent.runtime import VoiceReActRuntime
from skills_voice_agent.server import build_llm, create_app
from skills_voice_agent.skills import SkillRegistry


async def _cmd_chat(message: str, skills_dir: Path) -> None:
    cfg = Settings.from_env()
    rt = VoiceReActRuntime(
        llm=build_llm(cfg),
        skills_dir=skills_dir,
        db_path=cfg.db_path,
        journal_dir=cfg.journal_dir,
    )
    out = await rt.chat(message)
    print(f"[Activated Skills]: {out.activated_skills} | [Tools]: {out.tools_called} | [Tokens]: {out.total_tokens}")
    print(out.reply)


def _cmd_skills(skills_dir: Path) -> None:
    reg = SkillRegistry(skills_dir)
    stats = reg.token_savings_stats()
    print(
        f"Progressive Disclosure Stats: catalog={int(stats['catalog_tokens'])} tokens vs "
        f"eager_full={int(stats['eager_tokens'])} tokens (saved {stats['saved_percent']}%)"
    )
    for s in reg.list_skills():
        print(f"- {s.name} ({s.path}): {s.description}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="skills-voice-agent")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_chat = sub.add_parser("chat", help="Run one turn with progressive skills + ReAct")
    p_chat.add_argument("message", type=str)
    p_chat.add_argument("--skills", type=Path, default=Path("skills"))

    p_sk = sub.add_parser("skills", help="Inspect skill catalog & token savings")
    p_sk.add_argument("--skills", type=Path, default=Path("skills"))

    p_srv = sub.add_parser("serve", help="Start FastAPI Voice & SSE Web UI")
    p_srv.add_argument("--host", type=str, default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8003)
    p_srv.add_argument("--skills", type=Path, default=Path("skills"))

    args = parser.parse_args()
    if args.cmd == "chat":
        asyncio.run(_cmd_chat(args.message, args.skills))
    elif args.cmd == "skills":
        _cmd_skills(args.skills)
    elif args.cmd == "serve":
        uvicorn.run(create_app(skills_dir=args.skills), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
