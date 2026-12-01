"""Mint a short-lived GitHub App installation token, once per Slack request.

Runs in the Vercel function, never in the sandbox. The App private key stays here; the sandbox only
ever gets an installation token, which expires after 1 hour and cannot mint further tokens. Anything
running in the sandbox can read and use that token until it expires, so what it can do is bounded
by the App's permissions, the repos it is installed on, and the branch rulesets — not by this code.
"""

import base64
import binascii
import json
import os
import time
import urllib.error
import urllib.request

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

GITHUB_API = "https://api.github.com"
# Pinned on purpose. 2022-11-28 is what unversioned requests get today and is supported until
# 2028-03-10 (the newest version is 2026-03-10). Bump it deliberately rather than silently
# inheriting whatever the default becomes. https://docs.github.com/en/rest/about-the-rest-api/api-versions
GITHUB_API_VERSION = "2022-11-28"

ENV_VARS = ("GITHUB_APP_ID", "GITHUB_INSTALLATION_ID", "GITHUB_APP_PRIVATE_KEY")


class GitHubNotConfigured(Exception):
    """None of the GitHub App env vars are set: the feature is off, say nothing."""


class GitHubTokenError(Exception):
    """The App is configured but minting failed. The message is safe to show in Slack."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _private_key():
    # Stored base64-encoded to survive multiline env var handling.
    raw = "".join(os.environ["GITHUB_APP_PRIVATE_KEY"].split())
    try:
        pem = base64.b64decode(raw, validate=True)
    except binascii.Error:
        pem = b""
    if not pem.startswith(b"-----BEGIN"):
        # Otherwise the failure is an opaque key-parsing error that points at nothing.
        raise GitHubTokenError(
            "GITHUB_APP_PRIVATE_KEY is expected to be the App's .pem, base64-encoded on one line "
            "(base64 -i key.pem | tr -d '\\n')"
        )
    return serialization.load_pem_private_key(pem, password=None)


def _app_jwt() -> str:
    """RS256 JWT identifying the App itself; only good for the token exchange below."""
    app_id = os.environ["GITHUB_APP_ID"].strip()
    now = int(time.time())
    claims = {
        "iat": now - 60,  # backdated to absorb clock skew; GitHub rejects future-dated JWTs
        "exp": now + 9 * 60,  # GitHub's max is 10 minutes
        # Numeric App ID. GitHub's docs now show the App's client ID here; both are accepted.
        "iss": int(app_id) if app_id.isdigit() else app_id,
    }
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    body = _b64url(json.dumps(claims).encode())
    signature = _private_key().sign(f"{header}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{header}.{body}.{_b64url(signature)}"


def mint_installation_token() -> dict:
    """{'token': ..., 'expires_at': ISO-8601}. Never log the token or assume its format.

    Raises GitHubNotConfigured if no env vars are set, GitHubTokenError for everything else.
    """
    present = [v for v in ENV_VARS if os.environ.get(v, "").strip()]
    if not present:
        raise GitHubNotConfigured()
    missing = [v for v in ENV_VARS if v not in present]
    if missing:
        raise GitHubTokenError(f"missing env var(s): {', '.join(missing)}")
    installation_id = os.environ["GITHUB_INSTALLATION_ID"].strip()
    if not installation_id.isdigit():
        raise GitHubTokenError("GITHUB_INSTALLATION_ID must be numeric")

    req = urllib.request.Request(
        f"{GITHUB_API}/app/installations/{installation_id}/access_tokens",
        method="POST",
        headers={
            "Authorization": f"Bearer {_app_jwt()}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": GITHUB_API_VERSION,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        try:
            message = json.load(exc).get("message")
        except Exception:
            message = None
        hint = {
            401: " (bad JWT: wrong App ID or key, or clock skew)",
            404: " (wrong GITHUB_INSTALLATION_ID, or the App is not installed)",
        }.get(exc.code, "")
        raise GitHubTokenError(f"GitHub returned {exc.code}: {message or exc.reason}{hint}") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise GitHubTokenError(f"could not reach GitHub: {getattr(exc, 'reason', exc)}") from None

    if not data.get("token"):
        raise GitHubTokenError("GitHub's response had no token")
    return {"token": data["token"], "expires_at": data.get("expires_at", "")}
