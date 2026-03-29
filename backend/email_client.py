"""
email_client.py — Send notification emails via SMTP (Gmail or any provider).
Uses only Python stdlib — no extra dependencies.
"""

import logging
import smtplib
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)


class EmailClient:
    def __init__(
        self,
        smtp_host: str,
        smtp_port: int,
        username: str,
        password: str,
        from_address: str,
        to_address: str,
    ):
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.username = username
        self.password = password
        self.from_address = from_address
        self.to_address = to_address

    def send(self, subject: str, body: str) -> None:
        msg = MIMEText(body, "plain")
        msg["Subject"] = subject
        msg["From"] = self.from_address
        msg["To"] = self.to_address

        with smtplib.SMTP_SSL(self.smtp_host, self.smtp_port) as server:
            server.login(self.username, self.password)
            server.sendmail(self.from_address, self.to_address, msg.as_string())

        logger.info(f"Email sent to {self.to_address}: {subject!r}")
