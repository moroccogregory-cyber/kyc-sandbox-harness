
import hashlib, hmac, json, os, time, sys
sys.path.insert(0, os.getcwd())
import signatures, extract
body = b'{"verification":{"status":"approved"}}'
os.environ["VERIFF_SHARED_SECRET"]="vsecret"; os.environ["ONFIDO_WEBHOOK_TOKEN"]="osecret"; os.environ["PERSONA_WEBHOOK_SECRET"]="psecret"
good = hmac.new(b"vsecret", body, hashlib.sha256).hexdigest()
print("veriff good:", signatures.verify("veriff", {"x-signature": good}, body)[:2])
print("veriff bad :", signatures.verify("veriff", {"x-signature": "00"}, body)[:2])
print("veriff none:", signatures.verify("veriff", {}, body)[:2])
ts = str(int(time.time()))
psig = hmac.new(b"psecret", f"{ts}.".encode()+body, hashlib.sha256).hexdigest()
print("persona good:", signatures.verify("persona", {"persona-signature": f"t={ts},v1={psig}"}, body)[:2])
print("persona stale:", signatures.verify("persona", {"persona-signature": f"t={int(ts)-900},v1={psig}"}, body)[:2])
oksig = hmac.new(b"osecret", body, hashlib.sha256).hexdigest()
print("onfido good:", signatures.verify("onfido", {"X-Signature": oksig}, body)[:2])
print("unknown provider:", signatures.verify("acme", {}, body)[:2])
del os.environ["VERIFF_SHARED_SECRET"]; os.environ["WEBHOOK_REQUIRE_SIGNATURE"]="1"
print("veriff nokey+require:", signatures.verify("veriff", {"x-signature": good}, body)[:2])
print("--- extraction ---")
veriff = {"verification":{"status":"approved","code":9001,"person":{"firstName":"Test","lastName":"Sandbox","dateOfBirth":"1990-01-01"},"document":{"type":"PASSPORT","number":"X1234567","country":"NLD","validUntil":"2030-01-01"}}}
print(json.dumps(extract.extract("veriff", veriff), indent=None))
persona = {"data":{"attributes":{"status":"completed","fields":{"name-first":"Test","name-last":"Sandbox","identification-number":"X1234567"}}}}
print(json.dumps(extract.extract("persona", persona)))
print("empty payload:", extract.extract("mock", {"hello":"world"}))
