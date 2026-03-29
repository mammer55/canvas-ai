"""
scheduler_agent.py — Proactive scheduled check-in messages.
Called at 10am and 8pm ET. Generates a thoughtful check-in based on the full picture,
saves it to DB, and sends a brief email notification.
"""

import logging
from datetime import datetime, timezone
from typing import List, Optional

from groq import Groq

from chat_agent import SYSTEM_PROMPT, MODEL, _format_assignments, _format_context

logger = logging.getLogger(__name__)

SCHEDULER_INSTRUCTIONS = """
You are about to send a proactive check-in message to the student. This is not a response to something they said — you're reaching out on your own.

Look at the full picture before you write anything:
- Consider ALL pending assignments, not just the nearest deadline
- Weigh: points value, assignment type (exams carry more weight than quizzes, which carry more than regular homework), proximity of due dates, and what the student has already said about each item
- If the student said they're on top of something, don't bring it up again unless it's urgent and unchanged
- If there's a high-stakes exam in 3 days and a small quiz tomorrow, lead with the exam — the quiz is secondary
- If deadlines are clustered together, acknowledge that reality
- If everything looks manageable, say so briefly and check in on how they're actually doing as a person

Write a single, natural message — not a report. One paragraph, maybe two if needed. Ask one genuine question at the end. Do not list assignments. Do not use bullet points. Write like a person who actually cares.
"""


class SchedulerAgent:
    def __init__(self, api_key: str):
        self.client = Groq(api_key=api_key)

    def generate_checkin(
        self,
        pending_assignments: List[dict],
        recent_messages: List[dict],
        user_context: List[dict],
    ) -> str:
        """Generate a proactive check-in message."""
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        assignments_text = _format_assignments(pending_assignments)
        context_text = _format_context(user_context)

        # Build recent conversation summary
        convo_lines = []
        for m in recent_messages[-10:]:
            role_label = "Student" if m["role"] == "user" else "You (assistant)"
            convo_lines.append(f"{role_label}: {m['content']}")
        convo_text = "\n".join(convo_lines) if convo_lines else "No recent conversation."

        context_block = (
            f"\n\n--- CURRENT CONTEXT ---\n"
            f"Current time: {now_str}\n\n"
            f"Pending assignments:\n{assignments_text}\n\n"
            f"What the student has shared previously:\n{context_text}\n\n"
            f"Recent conversation (last 10 messages):\n{convo_text}\n"
            f"--- END CONTEXT ---"
        )

        system_content = SYSTEM_PROMPT + context_block + "\n\n" + SCHEDULER_INSTRUCTIONS

        messages = [
            {"role": "system", "content": system_content},
            {
                "role": "user",
                "content": "[System: Generate a proactive check-in message now. Do not treat this as a user message — write your outreach naturally.]",
            },
        ]

        try:
            completion = self.client.chat.completions.create(
                model=MODEL,
                messages=messages,
                temperature=0.75,
                max_tokens=400,
            )
            return completion.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"Groq API error in scheduler: {e}")
            return "Hey — just checking in. How are you doing with everything on your plate right now?"
