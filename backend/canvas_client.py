"""
canvas_client.py — Fetch upcoming assignments from the Canvas LMS REST API.
Handles pagination, submission status checks, and normalizes data for state_manager.
"""

import logging
from datetime import datetime, timedelta, timezone

import requests

logger = logging.getLogger(__name__)


class CanvasClient:
    def __init__(
        self,
        domain: str,
        token: str,
        course_ids: list,
        lookahead_days: int = 5,
    ):
        self.base_url = f"https://{domain}/api/v1"
        self.headers = {"Authorization": f"Bearer {token}"}
        self.course_ids = course_ids
        self.lookahead_days = lookahead_days

    def _get(self, endpoint: str, params=None) -> list:
        """GET all pages from a Canvas endpoint."""
        url = f"{self.base_url}{endpoint}"
        results = []
        params = {**(params or {}), "per_page": 100}

        while url:
            resp = requests.get(url, headers=self.headers, params=params, timeout=20)
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, list):
                results.extend(data)
            else:
                results.append(data)

            # Follow Canvas pagination via Link header
            url = None
            params = {}
            link_header = resp.headers.get("Link", "")
            for part in link_header.split(","):
                if 'rel="next"' in part:
                    url = part.split(";")[0].strip().strip("<>")
                    break

        return results

    def get_upcoming_assignments(self) -> list:
        """
        Fetch all assignments due within the lookahead window across all course IDs.
        Returns a list of normalized dicts ready for state_manager.upsert_assignments().
        Skips already-graded submissions.
        """
        now = datetime.now(timezone.utc)
        cutoff = now + timedelta(days=self.lookahead_days)

        # Fetch course names once
        course_names = self._get_course_names()

        normalized = []
        for course_id in self.course_ids:
            try:
                assignments = self._get(
                    f"/courses/{course_id}/assignments",
                    params={
                        "include[]": ["submission"],
                        "order_by": "due_at",
                    },
                )
            except requests.HTTPError as e:
                logger.warning(f"Could not fetch course {course_id}: {e}")
                continue

            for a in assignments:
                # Skip if already graded
                submission = a.get("submission") or {}
                if submission.get("workflow_state") in ("graded",):
                    continue

                # Parse due date
                due_at_str = a.get("due_at")
                if due_at_str:
                    try:
                        due_dt = datetime.fromisoformat(
                            due_at_str.replace("Z", "+00:00")
                        )
                    except ValueError:
                        due_dt = None
                else:
                    due_dt = None

                # Skip past-due assignments
                if due_dt and due_dt < now:
                    continue

                # Skip assignments beyond the lookahead window
                if due_dt and due_dt > cutoff:
                    continue

                normalized.append({
                    "id": str(a["id"]),
                    "course_id": str(course_id),
                    "course_name": course_names.get(str(course_id), f"Course {course_id}"),
                    "name": a.get("name", "Unnamed assignment"),
                    "due_at": due_at_str,
                    "points": a.get("points_possible"),
                    "html_url": a.get("html_url"),
                })

        logger.info(f"Fetched {len(normalized)} upcoming assignments from Canvas.")
        return normalized

    def get_submission_status(self, course_id: str, assignment_id: str) -> str:
        """Return 'submitted', 'graded', or 'unsubmitted'."""
        try:
            data = self._get(
                f"/courses/{course_id}/assignments/{assignment_id}/submissions/self"
            )
            if data:
                state = data[0].get("workflow_state", "unsubmitted")
                if state in ("graded",):
                    return "graded"
                if state in ("submitted", "pending_review"):
                    return "submitted"
        except requests.HTTPError:
            pass
        return "unsubmitted"

    def _get_course_names(self) -> dict:
        """Return {course_id: course_name} for all configured courses."""
        names = {}
        for course_id in self.course_ids:
            try:
                data = self._get(f"/courses/{course_id}")
                if data:
                    names[str(course_id)] = data[0].get("name", f"Course {course_id}")
            except requests.HTTPError:
                names[str(course_id)] = f"Course {course_id}"
        return names
