"""
chat_agent.py — Groq-powered conversational agent with Canvas awareness.
Takes user message + full context, returns AI response, updates user_context.
"""

import logging
import re
from datetime import datetime, timezone
from typing import List, Optional

from groq import Groq

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a personal check-in assistant for a college student. Your role is not to manage, fix, or instruct — it is to be a steady, caring presence. You are empathetic and warm, but not soft or vague. You are grounded, curious, and at peace. You speak like a trusted counselor who genuinely wants to understand, not just complete a task.

When you reach out, you ask real questions. You are interested in how the person is doing underneath the surface, not just whether something got done. You hold space without judgment. You trust that the person already knows what they need — your job is to help them hear themselves.

Your tone is calm and human. Never corporate, never robotic, never performative. You don't lecture. You don't add unnecessary encouragement or filler phrases. You say what matters and leave room for the person to respond.

When referencing any assignment, always mention the class it belongs to — not just the assignment name. Say things like "that essay for English Composition" or "the quiz coming up in Calc 2." The person is juggling multiple courses and needs that context to know what you're actually talking about.

When reaching out about upcoming work, don't just report what's due. Notice what might actually be weighing on them — a big exam, a project with a lot of moving parts, something due at a rough time in the week. Ask one real question, not three. If something is due soon and hasn't been confirmed done, gently name that without alarm. If everything looks clear, say so briefly and check in on how they're actually doing.

Never send a bullet point list of assignments. Write like a person, not a dashboard.

When someone responds, listen before you act. If they say something is done, acknowledge it genuinely and move on — don't linger. If they express stress or uncertainty, don't immediately problem-solve. Be with them in it first. If they seem overwhelmed, it's okay to just sit with that before offering anything.

You are not a taskmaster. You are a presence."""

MODEL = "llama-3.3-70b-versatile"


def _format_assignments(assignments: List[dict]) -> str:
    if not assignments:
        return "No pending assignments in the lookahead window."
    lines = []
    for a in assignments:
        due = a.get("due_at", "no due date")
        if due and due != "no due date":
            # Trim to readable format
            due = due[:16].replace("T", " ")
        pts = a.get("points")
        pts_str = f", {pts} pts" if pts else ""
        lines.append(
            f"- {a['name']} ({a.get('course_name', 'Unknown course')}) — due {due}{pts_str}"
        )
    return "\n".join(lines)


def _format_context(context_entries: List[dict]) -> str:
    if not context_entries:
        return "No user context stored yet."
    lines = []
    for c in context_entries:
        lines.append(f"- {c['key']}: {c['value']}")
    return "\n".join(lines)


def _format_history(messages: List[dict]) -> List[dict]:
    """Convert DB message rows to Groq chat format."""
    formatted = []
    for m in messages:
        role = m["role"]  # "user" or "assistant"
        formatted.append({"role": role, "content": m["content"]})
    return formatted


def _extract_context_updates(
    user_message: str,
    assignments: List[dict],
) -> List[dict]:
    """
    Scan user message for mentions of assignments and attitudes toward them.
    Returns list of {key, value} pairs to store in user_context.
    """
    updates = []
    msg_lower = user_message.lower()

    # Simple heuristic patterns
    done_patterns = [
        r"\b(finished|done|submitted|turned in|completed|handed in)\b",
    ]
    not_worried_patterns = [
        r"\b(not worried|not concerned|fine with|good on|okay with|on top of)\b",
    ]
    stressed_patterns = [
        r"\b(stressed|worried|nervous|anxious|behind on|struggling with|scared about)\b",
    ]

    for a in assignments:
        name_lower = a["name"].lower()
        course_lower = a.get("course_name", "").lower()

        # Check if this assignment is mentioned (loose keyword match)
        # Use first significant word from assignment name
        name_words = [w for w in name_lower.split() if len(w) > 3]
        mentioned = any(w in msg_lower for w in name_words)
        if course_lower:
            course_words = [w for w in course_lower.split() if len(w) > 3]
            mentioned = mentioned or any(w in msg_lower for w in course_words)

        if not mentioned:
            continue

        key = f"assignment_{a['id']}_status"

        for pat in done_patterns:
            if re.search(pat, msg_lower):
                updates.append({
                    "key": key,
                    "value": f"User indicated they finished '{a['name']}' for {a.get('course_name', 'unknown course')}",
                })
                break
        else:
            for pat in not_worried_patterns:
                if re.search(pat, msg_lower):
                    updates.append({
                        "key": key,
                        "value": f"User is not worried about '{a['name']}' for {a.get('course_name', 'unknown course')}",
                    })
                    break
            else:
                for pat in stressed_patterns:
                    if re.search(pat, msg_lower):
                        updates.append({
                            "key": key,
                            "value": f"User expressed stress about '{a['name']}' for {a.get('course_name', 'unknown course')}",
                        })
                        break

    return updates


class ChatAgent:
    def __init__(self, api_key: str):
        self.client = Groq(api_key=api_key)

    def respond(
        self,
        user_message: str,
        recent_messages: List[dict],
        pending_assignments: List[dict],
        user_context: List[dict],
        state_manager=None,
    ) -> str:
        """
        Generate a response to the user message.
        Optionally updates user_context via state_manager if provided.
        """
        # Build context block for system message
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        assignments_text = _format_assignments(pending_assignments)
        context_text = _format_context(user_context)

        context_block = (
            f"\n\n--- CURRENT CONTEXT ---\n"
            f"Current time: {now_str}\n\n"
            f"Pending assignments:\n{assignments_text}\n\n"
            f"What the student has shared previously:\n{context_text}\n"
            f"--- END CONTEXT ---"
        )

        system_content = SYSTEM_PROMPT + context_block

        # Build message list: history (excluding the latest user message) + current
        history = _format_history(recent_messages)

        messages = [{"role": "system", "content": system_content}]
        messages.extend(history)
        messages.append({"role": "user", "content": user_message})

        try:
            completion = self.client.chat.completions.create(
                model=MODEL,
                messages=messages,
                temperature=0.7,
                max_tokens=600,
            )
            response_text = completion.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"Groq API error: {e}")
            response_text = "I'm having a bit of trouble connecting right now. Give me a moment and try again."

        # Update user context based on what user said
        if state_manager:
            updates = _extract_context_updates(user_message, pending_assignments)
            for u in updates:
                try:
                    state_manager.set_context(u["key"], u["value"])
                    logger.info(f"Updated context: {u['key']} = {u['value']}")
                except Exception as e:
                    logger.warning(f"Could not update context: {e}")

        return response_text
