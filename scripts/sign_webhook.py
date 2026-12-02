#!/usr/bin/env python3
"""Print a signed-webhook curl command or the header value, for testing the sink.

    python scripts/sign_webhook.py onfido '{"payload": {...}}'          # header value
    python scripts/sign_webhook.py veriff @payload.json --curl URL     # ready-to-run curl

Secret comes from the same env var the app enforces (ONFIDO_WEBHOOK_TOKEN,
PERSONA_WEBHOOK_SECRET, VERIFF_SHARED_SECRET, MOCK_WEBHOOK_SECRET). Persona's scheme needs
a timestamp, so it emits `Persona-Signature: t=…,v1=…` and a header named the same.
"""
import argparse
import hashlib
import hmac
import os
import time

HEADER = {"onfido": "X-Signature", "persona": "Persona-Signature", "veriff": "X-Signature",
          "mock": "X-Signature"}
ENV = {"onfido": "ONFIDO_WEBHOOK_TOKEN", "persona": "PERSONA_WEBHOOK_SECRET",
       "veriff": "VERIFF_SHARED_SECRET", "mock": "MOCK_WEBHOOK_SECRET"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("provider", choices=sorted(HEADER))
    ap.add_argument("body", help="JSON text, or @file")
    ap.add_argument("--curl", metavar="URL", help="print a full curl command")
    args = ap.parse_args()
    secret = os.environ.get(ENV[args.provider], "")
    if not secret:
        raise SystemExit(f"{ENV[args.provider]} is not set")
    body = open(args.body[1:], "rb").read() if args.body.startswith("@") else args.body.encode()
    if args.provider == "persona":
        ts = str(int(time.time()))
        sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
        value = f"t={ts},v1={sig}"
    else:
        value = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    header = f"{HEADER[args.provider]}: {value}"
    if args.curl:
        print(f"curl -s -i -X POST '{args.curl}' -H 'content-type: application/json' "
              f"-H '{header}' --data-binary '{body.decode()}'")
    else:
        print(header)


if __name__ == "__main__":
    main()
