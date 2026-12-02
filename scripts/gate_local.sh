#!/usr/bin/env bash
# Local gate: persistence + signature enforcement + field extraction, mock provider only.
set -u
cd "$(dirname "$0")/.." || exit 1
IMG=/Users/unkownstepper/Downloads/Passport_SPECIMEN_mockup.jpg
export HARNESS_USER=admin HARNESS_PASS=test MOCK_WEBHOOK_SECRET=mocksecret
export EVENTS_DB="$PWD/.gate/events.db"
rm -rf .gate; mkdir -p .gate
U=http://127.0.0.1:8899
start() { nohup .venv/bin/python -m uvicorn kyc_harness.app:app --port 8899 --log-level warning >.gate/server.log 2>&1 & echo $! > .gate/pid; for i in $(seq 1 40); do curl -sf $U/health >/dev/null && return 0; sleep .25; done; echo "server did not start"; return 1; }
stop() { kill "$(cat .gate/pid)" 2>/dev/null; wait 2>/dev/null; sleep .5; }
A="-u admin:test"
start || exit 1
echo "== 1 health =="; curl -s $A $U/health; echo
echo "== 2 mock upload =="; curl -s $A -F provider=mock -F file=@"$IMG" $U/api/verify | head -c 200; echo
echo "== 3 mock hosted =="; curl -s $A -F provider=mock $U/api/start_verification | head -c 160; echo
echo "== 4 missing keys (onfido/persona/veriff) =="
for p in onfido persona veriff; do curl -s $A -F provider=$p $U/api/start_verification | head -c 140; echo; done
BEFORE=$(curl -s $A $U/api/events | python3 -c 'import json,sys;print(len(json.load(sys.stdin)["events"]))')
echo "== 5 unsigned with secret set =="; curl -s -o /dev/null -w '%{http_code}\n' -X POST $U/webhook/mock -H 'content-type: application/json' -d '{"x":1}'
echo "== 6 wrong signature =="; curl -s -o /dev/null -w '%{http_code}\n' -X POST $U/webhook/mock -H 'X-Signature: deadbeef' -H 'content-type: application/json' -d '{"x":1}'
MID=$(curl -s $A $U/api/events | python3 -c 'import json,sys;print(len(json.load(sys.stdin)["events"]))')
echo "events before=$BEFORE after two forged=$MID (must match)"
BODY='{"payload":{"resource_type":"report","action":"report.completed","object":{"name":"document","status":"complete","result":"clear","properties":{"first_name":"Test","last_name":"Sandbox","document_type":"passport","document_number":"X1234567","date_of_birth":"1990-01-01","issuing_country":"NLD","mrz_line2":"P<NLDSPECIMEN<<TEST<<SANDBOX"}}}}'
SIG=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac mocksecret -hex | sed 's/^.*= //')
echo "== 7 correct signature =="; curl -s -o /dev/null -w '%{http_code}\n' -X POST $U/webhook/mock -H "X-Signature: $SIG" -H 'content-type: application/json' -d "$BODY"
echo "== 8 extraction in event log =="; curl -s $A $U/api/events | python3 -c 'import json,sys;e=json.load(sys.stdin)["events"][-1];print(e["signature"], e["extracted"])'
echo "== 9 restart, events survive =="; stop; start; curl -s $A $U/api/events | python3 -c 'import json,sys;d=json.load(sys.stdin)["events"];print("events after restart:",len(d))'
echo "== 10 both entry points import =="
cd kyc_harness && ../.venv/bin/python -c 'import app;print("app:app ok")' && cd ..
.venv/bin/python -c 'import kyc_harness.app;print("kyc_harness.app:app ok")'
.venv/bin/python -c 'import kyc_harness.app as m;print("routes:", sorted({r.path for r in m.app.routes}))'
stop
