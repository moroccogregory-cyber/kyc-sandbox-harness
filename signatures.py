"""Webhook signature verification, per vendor.

Each vendor signs the raw request body with a shared secret; without checking it anyone who
can reach /webhook/{provider} can post a fake "approved". Rules:

- secret configured for that provider  -> signature REQUIRED and must match (else 401)
- no secret configured                -> accepted, but tagged "unconfigured" in the event log
- WEBHOOK_REQUIRE_SIGNATURE=1         -> no secret at all is a 401 too (fail closed)

Secrets are per provider env vars; Veriff reuses VERIFF_SHARED_SECRET, which the API already
needs to create sessions.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time

SECRET_ENV = {
    "onfido": "ONFIDO_WEBHOOK_TOKEN",
    "persona": "PERSONA_WEBHOOK_SECRET",
    "veriff": "VERIFF_SHARED_SECRET",
    "mock": "MOCK_WEBHOOK_SECRET",
}
TOLERANCE_S = 300


def _required() -> bool:
    return os.environ.get("WEBHOOK_REQUIRE_SIGNATURE", "").strip().lower() in {"1", "true", "yes", "on"}


def _hex(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.strip().lower(), b.strip().lower())


def _persona(secret: str, header: str, body: bytes) -> tuple[bool, str]:
    """Persona sends `t=<unix>,v1=<hex>`; signed payload is b'<t>.<body>'."""
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    ts, sig = parts.get("t", ""), parts.get("v1", "") or parts.get("v0", "")
    if not ts or not sig:
        return False, "malformed Persona-Signature (want t=…,v1=…)"
    try:
        age = abs(time.time() - int(ts))
    except ValueError:
        return False, "non-numeric timestamp"
    if age > TOLERANCE_S:
        return False, f"timestamp skewed by {int(age)}s"
    return _eq(sig, _hex(secret, f"{ts}.".encode() + body)), "hmac-sha256 over '<t>.<body>'"


def verify(provider: str, headers: dict[str, str], body: bytes) -> tuple[bool, str, str]:
    """Return (accepted, mode, detail). mode: verified | unconfigured | invalid."""
    env = SECRET_ENV.get(provider)
    if env is None:
        return not _required(), "unconfigured", f"no signature scheme for {provider!r}"
    secret = os.environ.get(env, "")
    if not secret:
        if _required():
            return False, "invalid", f"{env} is not set and WEBHOOK_REQUIRE_SIGNATURE=1"
        return True, "unconfigured", f"{env} not set — payload accepted unverified"

    lower = {k.lower(): v for k, v in headers.items()}
    if provider == "persona":
        header = lower.get("persona-signature", "")
        if not header:
            return False, "invalid", "missing Persona-Signature header"
        ok, detail = _persona(secret, header, body)
        return ok, ("verified" if ok else "invalid"), detail

    header = lower.get("x-signature", "") or lower.get("x-hmac-signature", "")
    if not header:
        return False, "invalid", "missing X-Signature header"
    ok = _eq(header, _hex(secret, body))
    return ok, ("verified" if ok else "invalid"), (f"hmac-sha256 over raw body with {env}" if ok
                                                   else f"signature does not match {env}")
