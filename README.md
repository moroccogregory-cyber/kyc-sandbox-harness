# KYC sandbox harness

Two steps: upload a test document (mock / Onfido / Persona / Veriff), then start the vendor's
**hosted flow** for selfie/liveness capture — that step always happens on the vendor's own hosted
page/SDK, never as a plain upload. Built for integration testing only — sandbox modes never verify
real documents or identities.

## Run locally

Both entry points below work, from the repo root or from anywhere (the `kyc_harness/` package is a
thin shim over the root `app.py`; the Docker image runs `app:app`):

    .venv/bin/python -m uvicorn kyc_harness.app:app --host 127.0.0.1 --port 8899
    # or from inside kyc_harness/:
    uvicorn app:app --host 127.0.0.1 --port 8899
    open http://127.0.0.1:8899

Python 3.9 works (requirements pull `eval_type_backport` on <3.10); the image is 3.12.

Without keys only **mock** works; the other providers report exactly which env var is missing
(as clean JSON, no crash).

## Step 1 — Document upload

`POST /api/verify` — `provider`, `file` (front), optional `file_back`, optional `first_name` /
`last_name` / `date_of_birth`. What each vendor does with them:

- **Onfido**: name goes on the applicant; front image uploaded as `side=front`, the back image
  (if given) as `side=back`.
- **Persona**: name goes into the inquiry's fields; documents are NOT uploaded here — Persona
  takes them inside its hosted flow (step 2).
- **Veriff**: name goes on the session's person. The uploaded image is NOT sent to Veriff —
  document + selfie go through the hosted flow (step 2).
- **mock**: simulates; echoes the fields and filenames back.

Uploads are capped at 15 MB.

## Step 2 — Hosted flow (selfie/liveness)

`POST /api/start_verification` — `provider`, optional `first_name` / `last_name` /
`date_of_birth`. Returns the vendor's hosted-flow entry point:

- **Onfido**: creates an applicant, then an SDK token (`ONFIDO_REFERRER` must match where the
  Web SDK is mounted). The page **mounts Onfido's own Web SDK** against that token
  (`import('https://sdk.onfido.com/v14/Onfido.js')` → `Onfido.init({token, containerId})`), so the
  vendor's real capture/liveness screens run in-page; the token is also printed for manual use.
- **Persona**: creates a sandbox Inquiry from `PERSONA_TEMPLATE_ID` and returns its hosted-flow
  URL (`https://inquiry.withpersona.com/verify?inquiry-id=…`) — the create-inquiry response
  itself carries no URL, the harness builds the canonical one.
- **Veriff**: creates a test-integration session (HMAC-SHA256 signed) and returns
  `verification.url`, the hosted flow, plus the session id. Test integrations never auto-decide —
  force the result in the Veriff Customer Portal.
- **mock**: simulates the step (returns a fake session id, no real hosted flow) so the full two-step
  flow can be exercised end to end without any vendor keys.

Every call — document upload, hosted-flow start, and incoming webhooks at `/webhook/{provider}` —
is written to the event log (`GET /api/events`, last 50 shown, 500 retained) and listed live under
"Latest events". Events are stored in SQLite (`EVENTS_DB`, default `data/events.db`) so they
survive a restart; the file is git- and docker-ignored. To keep them across a redeploy, mount a
volume and point `EVENTS_DB` at it (e.g. `/data/events.db`).

Webhook payloads are additionally mined for the decision and the identity fields the vendor
actually read (`first_name`, `document_number`, `date_of_birth`, MRZ lines, …). Those are shown
per event as `vendor-extracted:` — deliberately the vendor's data, not an echo of what we posted.

## Deploy on Dokploy (your server)

1. Push this repo to GitHub under moroccogregory-cyber.
2. Dokploy → Create Application → Git → pick the repo; the Dockerfile sits at the repo root, so
   build path = repo root and Dockerfile path = `Dockerfile`.
3. Environment: paste the variables from `.env.example` (sandbox keys only!). Set
   `HARNESS_USER`/`HARNESS_PASS` so the harness isn't open to the internet. Set
   `ONFIDO_REFERRER` to the public domain (wildcard allowed), `PERSONA_TEMPLATE_ID` to a sandbox
   inquiry template, `VERIFF_CALLBACK` to `https://<public-domain>/webhook/veriff`.
4. Domain: point e.g. `kyc.bestelappje.com` at it, enable HTTPS (Let's Encrypt in Dokploy).
   For signature enforcement also set `ONFIDO_WEBHOOK_TOKEN`, `PERSONA_WEBHOOK_SECRET` and
   `MOCK_WEBHOOK_SECRET` (Veriff already reuses `VERIFF_SHARED_SECRET`).
5. Deploy. Health check path: `/health` (intentionally unauthenticated, for the platform probe).

## Security notes

- Sandbox credentials only; never put live keys here. `ONFIDO_API_TOKEN` is rejected unless it
  starts with `api_sandbox`; Persona/Veriff keys must be the vendor's sandbox/test-integration
  credentials — this harness refuses to proceed on a missing/malformed key rather than silently
  calling a production endpoint.
- Basic auth protects `/`, the API routes and `/api/events`; `/health` stays open for the Dokploy
  probe. `/docs` is only enabled when no auth is configured.
- `/webhook/{provider}` stays outside basic auth (vendor servers can't answer it) — so it is
  **signature-checked** instead: HMAC-SHA256 of the raw body (`X-Signature`) with
  `ONFIDO_WEBHOOK_TOKEN` / `VERIFF_SHARED_SECRET` / `MOCK_WEBHOOK_SECRET`, or Persona's
  `Persona-Signature: t=…,v1=…` over `<t>.<body>` with `PERSONA_WEBHOOK_SECRET` (5-minute skew
  window). A bad, missing or stale signature is a **401 and is not logged**, so a forged POST
  cannot pollute the event list. With no secret set the payload is accepted and tagged
  `unconfigured`; `WEBHOOK_REQUIRE_SIGNATURE=1` makes that fail closed. Sign a test request with
  `python scripts/sign_webhook.py veriff @payload.json --curl https://host/webhook/veriff`.
- Provider segments are strictly validated and payloads size-capped; the UI renders every event
  field as text (no HTML injection from webhook contents).
- Persistent state is the event log only (SQLite); no external database.
