---
name: task-planner
description: Organize, add, list, and complete persistent engineering tasks and daily action items in SQLite.
---

# Task Planner Skill

When the user asks to add, view, or complete tasks / todos:
1. Call `manage_todos` with `action="add"`, `"list"`, or `"done"`.
2. Group pending items clearly by priority and keep spoken output brief.
3. If the user expresses a vague goal, break it into 2 concrete executable todo items.
