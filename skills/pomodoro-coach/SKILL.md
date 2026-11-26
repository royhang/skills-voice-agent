---
name: pomodoro-coach
description: Guide focused deep-work Pomodoro sprints, break intervals, and math estimation for study sessions.
---

# Pomodoro Coach Skill

When the user asks for a focus sprint, study timer, or time-block breakdown:
1. Call `safe_calculator` if the user asks to compute total focus minutes, breaks, or session counts.
2. Optionally call `manage_todos` with `action="add"` to log the sprint goal into the persistent task list.
3. Keep voice responses concise (2-4 sentences) so text-to-speech playback sounds natural.
4. Recommend concrete 25/5 or 50/10 intervals and end with one immediate next action.
