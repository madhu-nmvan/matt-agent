"""Slack bot: when mentioned, reply in the thread with a random number.

Vercel serves this file at /api/slack/events. Uses only the Python standard library.
"""

import hashlib
import hmac
import json
import os
import random
import time
import urllib.request
from http.server import BaseHTTPRequestHandler

SIGNING_SECRET = os.environ.get("SLACK_SIGNING_SECRET", "")
BOT_TOKEN = os.environ.get("SLACK_BOT_TOKEN", "")


def is_valid_slack_request(raw_body: bytes, timestamp: str | None, signature: str | None) -> bool:
    """Verify the request really came from Slack.

    https://api.slack.com/authentication/verifying-requests-from-slack
    """
    if not (SIGNING_SECRET and timestamp and signature):
        return False
    try:
        # Reject requests older than 5 minutes (replay protection).
        if abs(time.time() - int(timestamp)) > 60 * 5:
            return False
    except ValueError:
        return False

    base = f"v0:{timestamp}:".encode() + raw_body
    expected = "v0=" + hmac.new(SIGNING_SECRET.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def reply_with_random_number(channel: str, thread_ts: str) -> None:
    number = random.randint(1, 100)
    req = urllib.request.Request(
        "https://slack.com/api/chat.postMessage",
        data=json.dumps({"channel": channel, "thread_ts": thread_ts, "text": f"🎲 {number}"}).encode(),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {BOT_TOKEN}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=2.5) as resp:
        data = json.load(resp)
    if not data.get("ok"):
        print("chat.postMessage failed:", data.get("error"))


class handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: str = "ok", content_type: str = "text/plain") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(length)

        if not is_valid_slack_request(
            raw_body,
            self.headers.get("X-Slack-Request-Timestamp"),
            self.headers.get("X-Slack-Signature"),
        ):
            return self._send(401, "Invalid signature")

        payload = json.loads(raw_body)

        # One-time handshake when you set the Request URL in Slack.
        if payload.get("type") == "url_verification":
            return self._send(200, json.dumps({"challenge": payload.get("challenge")}), "application/json")

        # Slack retries if it doesn't get a response within 3s; ignore retries to avoid double replies.
        if self.headers.get("X-Slack-Retry-Num"):
            return self._send(200)

        event = payload.get("event") or {}
        if payload.get("type") == "event_callback" and event.get("type") == "app_mention":
            # Reply in the existing thread, or start a thread on the mentioning message.
            thread_ts = event.get("thread_ts") or event.get("ts")
            try:
                reply_with_random_number(event["channel"], thread_ts)
            except Exception as exc:  # never fail the ack, or Slack will retry
                print("Failed to reply:", exc)

        return self._send(200)
