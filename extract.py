"""Pull decision + extracted identity fields out of a vendor webhook payload.

The point is that /api/events shows what the *vendor* read, not the params we posted. Every
vendor nests these differently and camel/snake-cases them differently, so this is one
whitelist scan over the whole payload: only known keys are lifted, values must be short
scalars, and each provider gets an explicit first pass for its documented shape.
"""
from __future__ import annotations

from typing import Any

KEY_MAP = {
    # names
    "first_name": "first_name", "firstname": "first_name", "name-first": "first_name",
    "last_name": "last_name", "lastname": "last_name", "name-last": "last_name",
    "full_name": "full_name", "fullname": "full_name",
    # document
    "document_type": "document_type", "documenttype": "document_type", "type": "document_type",
    "document_number": "document_number", "documentnumber": "document_number",
    "number": "document_number", "identification-number": "document_number",
    "issuing_country": "issuing_country", "issuingcountry": "issuing_country",
    "country": "issuing_country", "country_of_issue": "issuing_country",
    "expiry_date": "expiry_date", "expirydate": "expiry_date",
    "expiration_date": "expiry_date", "validUntil": "expiry_date", "valid_until": "expiry_date",
    "validFrom": "issue_date", "valid_from": "issue_date", "issue_date": "issue_date",
    "date_of_birth": "date_of_birth", "dateofbirth": "date_of_birth",
    "birthdate": "date_of_birth", "dob": "date_of_birth", "birth_date": "date_of_birth",
    "nationality": "nationality", "gender": "gender", "sex": "gender",
    "mrz_line1": "mrz_line1", "mrz_line2": "mrz_line2", "mrz_line3": "mrz_line3",
    "mrz": "mrz",
}
STATUS_KEYS = ("status", "result", "decision", "outcome", "decision_code", "code")


def _scalar(v: Any) -> bool:
    return isinstance(v, (str, int, float)) and not isinstance(v, bool) and 0 < len(str(v)) <= 64


def _walk(node: Any, fields: dict, statuses: dict, depth: int = 0) -> None:
    if depth > 8:
        return
    if isinstance(node, dict):
        for key, val in node.items():
            low = str(key)
            canon = KEY_MAP.get(low) or KEY_MAP.get(low.lower())
            if canon and canon not in fields and _scalar(val):
                fields[canon] = val
            elif low.lower() in STATUS_KEYS and _scalar(val) and low.lower() not in statuses:
                statuses[low.lower()] = val
            else:
                _walk(val, fields, statuses, depth + 1)
    elif isinstance(node, list):
        for item in node:
            _walk(item, fields, statuses, depth + 1)


def extract(provider: str, payload: Any) -> dict:
    """Best-effort decision + fields. Empty dict when nothing recognisable is present."""
    out: dict[str, Any] = {}
    if isinstance(payload, dict):
        # Persona keeps its user-supplied/extracted values under attributes.fields with
        # hyphenated keys — normalise those first so they beat anything generic.
        attrs = (payload.get("data") or {}).get("attributes") if isinstance(payload.get("data"), dict) else None
        if isinstance(attrs, dict):
            for key, val in (attrs.get("fields") or {}).items():
                canon = KEY_MAP.get(str(key)) or KEY_MAP.get(str(key).lower())
                if canon and _scalar(val) and canon not in out:
                    out[canon] = val
    fields: dict[str, Any] = {}
    statuses: dict[str, Any] = {}
    _walk(payload, fields, statuses)
    for key, val in fields.items():
        out.setdefault(key, val)
    if statuses:
        out["_status"] = statuses
    summary = {k: v for k, v in statuses.items() if k in {"status", "result", "decision", "outcome"}}
    if summary:
        out["decision"] = summary
    # drop the noise: only return something when at least one field or one decision landed
    if not fields and not summary:
        return {}
    out["provider"] = provider
    return out
