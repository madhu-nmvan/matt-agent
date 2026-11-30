"""Slack bot: when mentioned, run the message as a Claude Code prompt in an E2B sandbox
and reply in the thread with Claude's answer.

Vercel serves this file at /api/slack/events.
"""

import hashlib
import hmac
import json
import os
import re
import shlex
import time
import urllib.request
from http.server import BaseHTTPRequestHandler

from e2b import Sandbox

SIGNING_SECRET = os.environ.get("SLACK_SIGNING_SECRET", "")
BOT_TOKEN = os.environ.get("SLACK_BOT_TOKEN", "")
E2B_TEMPLATE = os.environ.get("E2B_TEMPLATE", "claude-code")
# Long-lived Claude subscription token from `claude setup-token`.
CLAUDE_CODE_OAUTH_TOKEN = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")

# Stay under Vercel's default 300s function limit.
CLAUDE_TIMEOUT_S = 240
SANDBOX_TIMEOUT_S = 270
SLACK_MAX_TEXT = 39_000

MENTION_RE = re.compile(r"<@[A-Z0-9]+>")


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


def slack_api(method: str, body: dict) -> dict:
    req = urllib.request.Request(
        f"https://slack.com/api/{method}",
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {BOT_TOKEN}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.load(resp)
    if not data.get("ok"):
        print(f"{method} failed:", data.get("error"))
    return data


def run_claude(prompt: str) -> str:
    """Start a fresh E2B sandbox, run Claude Code headless with the prompt, return its output."""
    if not CLAUDE_CODE_OAUTH_TOKEN:
        raise RuntimeError("CLAUDE_CODE_OAUTH_TOKEN is not set")
    sbx = Sandbox.create(
        E2B_TEMPLATE,
        timeout=SANDBOX_TIMEOUT_S,
        envs={"CLAUDE_CODE_OAUTH_TOKEN": CLAUDE_CODE_OAUTH_TOKEN},
    )
    try:
        result = sbx.commands.run(
            # The sandbox is disposable and isolated, so Claude may use tools without prompts.
            f"claude --dangerously-skip-permissions -p {shlex.quote(prompt)}",
            cwd="/home/user",
            timeout=CLAUDE_TIMEOUT_S,
        )
        return result.stdout.strip() or "(Claude returned no output)"
    finally:
        sbx.kill()


def handle_mention(event: dict) -> None:
    channel = event["channel"]
    # Reply in the existing thread, or start a thread on the mentioning message.
    thread_ts = event.get("thread_ts") or event.get("ts")
    prompt = MENTION_RE.sub("", event.get("text", "")).strip()

    if not prompt:
        slack_api("chat.postMessage", {
            "channel": channel, "thread_ts": thread_ts,
            "text": "Mention me with a prompt, e.g. `@random-number-bot write a haiku about dice`.",
        })
        return

    placeholder = slack_api("chat.postMessage", {
        "channel": channel, "thread_ts": thread_ts, "text": "⏳ Working on it…",
    })

    try:
        answer = run_claude(prompt)
    except Exception as exc:
        print("Claude run failed:", repr(exc))
        answer = f"⚠️ Sorry, something went wrong: {exc}"

    if len(answer) > SLACK_MAX_TEXT:
        answer = answer[:SLACK_MAX_TEXT] + "\n…(truncated)"

    if placeholder.get("ok"):
        slack_api("chat.update", {"channel": channel, "ts": placeholder["ts"], "text": answer})
    else:
        slack_api("chat.postMessage", {"channel": channel, "thread_ts": thread_ts, "text": answer})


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

        # Claude takes longer than Slack's 3s ack window, so Slack will retry the event.
        # The first delivery keeps running and replies; retries are acked and ignored.
        if self.headers.get("X-Slack-Retry-Num"):
            return self._send(200)

        event = payload.get("event") or {}
        if payload.get("type") == "event_callback" and event.get("type") == "app_mention":
            try:
                handle_mention(event)
            except Exception as exc:  # never fail the ack, or Slack will retry
                print("Failed to handle mention:", exc)

        return self._send(200)
