"""
server.py — Flask REST API for the Canvas AI messaging app.
"""

import logging
import os
from typing import Optional

from flask import Flask, jsonify, request
from flask_cors import CORS

from chat_agent import ChatAgent
from state_manager import StateManager

logger = logging.getLogger(__name__)


def create_app(
    state: Optional[StateManager] = None,
    chat_agent: Optional[ChatAgent] = None,
) -> Flask:
    app = Flask(__name__)
    CORS(app, origins="*")

    # Allow injection for testing; otherwise expect them set on app.config
    if state is not None:
        app.config["STATE"] = state
    if chat_agent is not None:
        app.config["CHAT_AGENT"] = chat_agent

    def get_state() -> StateManager:
        return app.config["STATE"]

    def get_agent() -> ChatAgent:
        return app.config["CHAT_AGENT"]

    # ── Health ───────────────────────────────────────────────────────────────

    @app.route("/api/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok"})

    # ── Messages ─────────────────────────────────────────────────────────────

    @app.route("/api/messages", methods=["GET"])
    def get_messages():
        try:
            messages = get_state().get_messages()
            return jsonify(messages)
        except Exception as e:
            logger.error(f"GET /api/messages error: {e}")
            return jsonify({"error": "Could not fetch messages"}), 500

    @app.route("/api/messages", methods=["POST"])
    def post_message():
        data = request.get_json(silent=True) or {}
        content = (data.get("content") or "").strip()
        if not content:
            return jsonify({"error": "content is required"}), 400

        state = get_state()
        agent = get_agent()

        try:
            # Save user message
            state.add_message("user", content)

            # Gather context
            recent = state.get_recent_messages(20)
            # Exclude the message we just added from the history passed to agent
            # (it'll be passed as the user turn directly)
            history = recent[:-1] if recent else []
            pending = state.get_pending_assignments()
            ctx = state.get_all_context()

            # Generate response
            ai_response = agent.respond(
                user_message=content,
                recent_messages=history,
                pending_assignments=pending,
                user_context=ctx,
                state_manager=state,
            )

            # Save assistant response
            state.add_message("assistant", ai_response)

            return jsonify({"response": ai_response}), 201

        except Exception as e:
            logger.error(f"POST /api/messages error: {e}")
            return jsonify({"error": "Failed to process message"}), 500

    # ── Assignments ───────────────────────────────────────────────────────────

    @app.route("/api/assignments", methods=["GET"])
    def get_assignments():
        try:
            assignments = get_state().get_pending_assignments()
            return jsonify(assignments)
        except Exception as e:
            logger.error(f"GET /api/assignments error: {e}")
            return jsonify({"error": "Could not fetch assignments"}), 500

    return app
