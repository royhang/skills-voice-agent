# Skills-Voice-Agent

> **无框架语音交互个人助手 & `SKILL.md` 渐进式披露引擎** — 纯 `asyncio` 手写 ReAct 运行时 + **Progressive Disclosure `SKILL.md` 加载器** + 安全 AST 数学计算器 + SQLite 待办/日记持久化 + 浏览器 Web Speech API 实时语音控制台。

[![CI](https://github.com/royhang/skills-voice-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/royhang/skills-voice-agent/actions/workflows/ci.yml)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

---

## 核心架构 (Architecture)

```mermaid
flowchart LR
    V[Web Speech API 🎙️ / Text] --> R[Framework-Free ReAct Runtime]
    R --> S1[System Prompt: Metadata Catalog Only]
    R --> A1[activate_skill -> On-Demand SKILL.md]
    R --> T1[Safe AST Calculator]
    R --> T2[SQLite Todos & Daily Journal]
    R --> T3[Agent Interview Flashcards]
    R --> TTS[SSE Stream + SpeechSynthesis 🔊]
```

### Progressive Disclosure 实测收益 (`skills-voice-agent skills`)

传统方式把所有技能提示词全量塞进 System Prompt，既浪费 Token 又导致上下文稀释；本项目在初始阶段**只注入 YAML Frontmatter 索引**，仅在匹配场景时调用 `activate_skill` 动态加载完整 `SKILL.md`：

| 加载方式 | 初始 System Prompt 体积 | Token 节省比例 |
| --- | ---: | ---: |
| 全量预加载 (`eager_full`) | 541 tokens | — |
| **渐进式披露 (`catalog_only`)** | **175 tokens** | **67.7% 节省** |

> 技能数量扩展到 20+ 个时，节省幅度会进一步放大到 85%+。

---

## 快速开始 (Quickstart)

```bash
git clone https://github.com/royhang/skills-voice-agent.git
cd skills-voice-agent

python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 运行全部测试
pytest -v

# 查看 Progressive Disclosure Token 节省统计
skills-voice-agent skills

# 命令行对话（自动按需激活对应 SKILL.md 并调用工具）
skills-voice-agent chat "抽查一道 MCP 面试题"

# 启动带语音输入/播报的 FastAPI SSE 控制台
skills-voice-agent serve --port 8003
# 浏览器打开 http://127.0.0.1:8003
```
