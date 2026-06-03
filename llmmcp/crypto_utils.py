"""
Application-level encryption for patient data at rest.
Key from env ENCRYPTION_KEY (base64 Fernet key). If unset, encrypt/decrypt are no-ops (pass-through).
"""
from __future__ import annotations

import base64
import json
import os
from typing import Any, Dict, List

_fernet = None


def _get_fernet():
    global _fernet
    if _fernet is not None:
        return _fernet
    key_b64 = os.environ.get("ENCRYPTION_KEY", "").strip()
    if not key_b64:
        return None
    try:
        from cryptography.fernet import Fernet
        key = key_b64.encode() if isinstance(key_b64, str) else key_b64
        _fernet = Fernet(key)
        return _fernet
    except Exception:
        return None


def _is_encrypted(value: Any) -> bool:
    """Heuristic: encrypted values are non-empty strings starting with 'gAAAAA' (Fernet base64)."""
    if not isinstance(value, str) or not value:
        return False
    return value.startswith("gAAAAA") or (value.startswith("g") and len(value) > 40)


def encrypt_value(value: Any) -> Any:
    """Encrypt a JSON-serializable value. Returns base64 string or original if no key."""
    f = _get_fernet()
    if f is None:
        return value
    try:
        payload = json.dumps(value, default=str).encode("utf-8")
        return f.encrypt(payload).decode("ascii")
    except Exception:
        return value


def decrypt_value(value: Any) -> Any:
    """Decrypt a value encrypted with encrypt_value. Returns original if not encrypted or no key."""
    f = _get_fernet()
    if f is None or not _is_encrypted(value):
        return value
    try:
        dec = f.decrypt(value.encode("ascii"))
        return json.loads(dec.decode("utf-8"))
    except Exception:
        return value


def decrypt_patient_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Decrypt known sensitive fields in a patient/vitals document."""
    out = dict(doc)
    if "demographics" in out and _is_encrypted(out["demographics"]):
        out["demographics"] = decrypt_value(out["demographics"])
    if "conditions" in out and _is_encrypted(out["conditions"]):
        out["conditions"] = decrypt_value(out["conditions"])
    if "latest_vitals" in out and out["latest_vitals"] and _is_encrypted(out["latest_vitals"]):
        out["latest_vitals"] = decrypt_value(out["latest_vitals"])
    return out


def decrypt_vitals_record(record: Dict[str, Any]) -> Dict[str, Any]:
    """Decrypt a single vitals record if stored encrypted."""
    if not record:
        return record
    if _is_encrypted(record.get("heart_rate")) or _is_encrypted(record.get("systolic_bp")):
        return decrypt_value(record) if _is_encrypted(record) else record
    return record


def decrypt_patient_summary(summary: Dict[str, Any]) -> Dict[str, Any]:
    """Decrypt patient summary returned by get_patient_summary."""
    out = dict(summary)
    if "patient" in out:
        out["patient"] = decrypt_patient_doc(out["patient"])
    return out


def decrypt_recent_vitals(data: Dict[str, Any]) -> Dict[str, Any]:
    """Decrypt recent vitals response. Records may be encrypted as whole list or per-record."""
    out = dict(data)
    records = out.get("records", [])
    if not records:
        return out
    decrypted: List[Dict[str, Any]] = []
    for r in records:
        if _is_encrypted(r):
            decrypted.append(decrypt_value(r))
        else:
            decrypted.append(decrypt_vitals_record(r))
    out["records"] = decrypted
    return out
