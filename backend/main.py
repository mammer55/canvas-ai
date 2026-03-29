"""
main.py — Entry point. Starts Flask API + APScheduler.

Usage:
    python3 main.py              # Start server + scheduler (runs forever)
    python3 main.py --checkin    # Fire scheduler job immediately, then keep running
"""

import logging
import os
import sys
import threading

import pytz
from apscheduler.schedulers.blocking import BlockingScheduler
from dotenv import load_dotenv

# Load .env from the same directory as this file
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

from canvas_client import CanvasClient
from chat_agent import ChatAgent
from email_client import EmailClient
from scheduler_agent import SchedulerAgent
from server import create_app
from state_manager import StateManager


def sync_canvas(canvas: CanvasClient, state: StateManager) -> None:
    logger.info("Syncing Canvas assignments...")
    try:
        assignments = canvas.get_upcoming_assignments()
        state.upsert_assignments(assignments)
        logger.info(f"Canvas sync complete: {len(assignments)} assignments.")
    except Exception:
        logger.exception("Canvas sync failed.")


def run_scheduled_checkin(
    scheduler_agent: SchedulerAgent,
    state: StateManager,
    email_client: EmailClient,
) -> None:
    logger.info("=== Running scheduled check-in ===")
    try:
        pending = state.get_pending_assignments()
        recent = state.get_recent_messages(10)
        ctx = state.get_all_context()

        message = scheduler_agent.generate_checkin(
            pending_assignments=pending,
            recent_messages=recent,
            user_context=ctx,
        )

        state.add_message("assistant", message)
        logger.info(f"Saved scheduled check-in ({len(message)} chars).")

        # Send notification email
        email_client.send(
            subject="you have a message",
            body="Hey — I left you a note. Open the app to see it.",
        )
        logger.info("Notification email sent.")

    except Exception:
        logger.exception("Scheduled check-in failed.")


def start_flask(app, port: int) -> None:
    """Run Flask in a daemon thread."""
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)


def main():
    # ── Config ───────────────────────────────────────────────────────────────
    db_path = os.environ.get("DB_PATH", "canvas_ai.db")
    flask_port = int(os.environ.get("FLASK_PORT", 5001))
    tz_name = os.environ.get("TIMEZONE", "America/New_York")
    lookahead_days = int(os.environ.get("LOOKAHEAD_DAYS", 5))

    morning_h, morning_m = map(
        int, os.environ.get("MORNING_JOB_TIME", "10:00").split(":")
    )
    evening_h, evening_m = map(
        int, os.environ.get("EVENING_JOB_TIME", "20:00").split(":")
    )

    # ── Clients ──────────────────────────────────────────────────────────────
    state = StateManager(db_path)
    state.init_db()

    canvas = CanvasClient(
        domain=os.environ["CANVAS_DOMAIN"],
        token=os.environ["CANVAS_ACCESS_TOKEN"],
        course_ids=[c.strip() for c in os.environ["CANVAS_COURSE_IDS"].split(",")],
        lookahead_days=lookahead_days,
    )

    groq_key = os.environ["GROQ_API_KEY"]
    chat_agent = ChatAgent(api_key=groq_key)
    scheduler_agent = SchedulerAgent(api_key=groq_key)

    email_client = EmailClient(
        smtp_host=os.environ.get("SMTP_HOST", "smtp.gmail.com"),
        smtp_port=int(os.environ.get("SMTP_PORT", 465)),
        username=os.environ["EMAIL_USERNAME"],
        password=os.environ["EMAIL_PASSWORD"],
        from_address=os.environ["EMAIL_FROM"],
        to_address=os.environ["EMAIL_TO"],
    )

    # ── Startup Canvas sync ──────────────────────────────────────────────────
    sync_canvas(canvas, state)

    # ── Flask ────────────────────────────────────────────────────────────────
    app = create_app(state=state, chat_agent=chat_agent)
    flask_thread = threading.Thread(
        target=start_flask,
        args=(app, flask_port),
        daemon=True,
        name="flask",
    )
    flask_thread.start()
    logger.info(f"Flask API running on http://0.0.0.0:{flask_port}")

    # ── Optional immediate check-in ──────────────────────────────────────────
    if "--checkin" in sys.argv:
        run_scheduled_checkin(scheduler_agent, state, email_client)

    # ── Scheduler ────────────────────────────────────────────────────────────
    tz = pytz.timezone(tz_name)
    scheduler = BlockingScheduler(timezone=tz)

    scheduler.add_job(
        func=run_scheduled_checkin,
        args=[scheduler_agent, state, email_client],
        trigger="cron",
        hour=morning_h,
        minute=morning_m,
        id="morning_checkin",
        max_instances=1,
        misfire_grace_time=3600,
    )
    scheduler.add_job(
        func=run_scheduled_checkin,
        args=[scheduler_agent, state, email_client],
        trigger="cron",
        hour=evening_h,
        minute=evening_m,
        id="evening_checkin",
        max_instances=1,
        misfire_grace_time=3600,
    )
    scheduler.add_job(
        func=sync_canvas,
        args=[canvas, state],
        trigger="interval",
        minutes=60,
        id="canvas_sync",
        max_instances=1,
        misfire_grace_time=300,
    )

    logger.info(
        f"Scheduler running — check-ins at {morning_h:02d}:{morning_m:02d} "
        f"and {evening_h:02d}:{evening_m:02d} {tz_name}. Ctrl+C to stop."
    )

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Shutting down.")


if __name__ == "__main__":
    main()
