"""MongoDB access for auth users (email, name, password_hash, patient_id, reset code)."""

from datetime import datetime, timezone
from typing import Any

from app.db.mongo import get_db
from app.services.auth import (
    COLLECTION_USERS,
    RESET_CODE_EXPIRE_MINUTES,
    generate_patient_id,
    hash_password,
)

# Hardcoded admin user; always ensured on startup
ADMIN_EMAIL = "admin@gmail.com"
ADMIN_NAME = "admin"
ADMIN_PASSWORD = "admin"
ADMIN_PATIENT_ID = "PAT-ADMIN00"

_db = None


def _users_collection():
    global _db
    if _db is None:
        _db = get_db()
    return _db[COLLECTION_USERS]


def ensure_indexes() -> None:
    col = _users_collection()
    col.create_index("email", unique=True)
    col.create_index("patient_id", unique=True)


def ensure_admin_user() -> None:
    """Create admin user (admin / admin@gmail.com / admin) if not present. Call on startup."""
    col = _users_collection()
    if col.find_one({"email": ADMIN_EMAIL}):
        return
    doc = {
        "email": ADMIN_EMAIL,
        "name": ADMIN_NAME,
        "password_hash": hash_password(ADMIN_PASSWORD),
        "patient_id": ADMIN_PATIENT_ID,
        "created_at": datetime.now(timezone.utc),
        "reset_code": None,
        "reset_code_expires": None,
        "reset_token": None,
        "reset_token_expires": None,
    }
    col.insert_one(doc)


def create_user(name: str, email: str, password: str) -> dict[str, Any]:
    """Create a new user with a generated patient_id. Raises if email exists."""
    col = _users_collection()
    email_lower = email.strip().lower()
    if col.find_one({"email": email_lower}):
        raise ValueError("Email already registered")
    patient_id = generate_patient_id()
    while col.find_one({"patient_id": patient_id}):
        patient_id = generate_patient_id()
    doc = {
        "email": email_lower,
        "name": name.strip(),
        "password_hash": hash_password(password),
        "patient_id": patient_id,
        "created_at": datetime.now(timezone.utc),
        "reset_code": None,
        "reset_code_expires": None,
        "reset_token": None,
        "reset_token_expires": None,
    }
    col.insert_one(doc)
    return {"email": doc["email"], "name": doc["name"], "patient_id": doc["patient_id"]}


def get_user_by_email(email: str) -> dict[str, Any] | None:
    col = _users_collection()
    return col.find_one({"email": email.strip().lower()})


def get_user_by_patient_id(patient_id: str) -> dict[str, Any] | None:
    col = _users_collection()
    return col.find_one({"patient_id": patient_id})


def set_reset_code(email: str, code: str) -> None:
    from datetime import timedelta

    col = _users_collection()
    expires = datetime.now(timezone.utc) + timedelta(minutes=RESET_CODE_EXPIRE_MINUTES)
    col.update_one(
        {"email": email.strip().lower()},
        {"$set": {"reset_code": code, "reset_code_expires": expires}},
    )


def clear_reset_code(email: str) -> None:
    col = _users_collection()
    col.update_one(
        {"email": email.strip().lower()},
        {"$set": {"reset_code": None, "reset_code_expires": None, "reset_token": None, "reset_token_expires": None}},
    )


def set_reset_token(email: str, token: str) -> None:
    from datetime import timedelta
    col = _users_collection()
    expires = datetime.now(timezone.utc) + timedelta(minutes=RESET_CODE_EXPIRE_MINUTES)
    col.update_one(
        {"email": email.strip().lower()},
        {"$set": {"reset_token": token, "reset_token_expires": expires, "reset_code": None, "reset_code_expires": None}},
    )


def get_user_by_reset_token(token: str) -> dict[str, Any] | None:
    col = _users_collection()
    user = col.find_one({"reset_token": token})
    if not user:
        return None
    expires = user.get("reset_token_expires")
    if not expires or expires < datetime.now(timezone.utc):
        return None
    return user


def reset_password_with_token(token: str, new_password: str) -> bool:
    """Verify reset token and set new password. Returns True if successful."""
    user = get_user_by_reset_token(token)
    if not user:
        return False
    col = _users_collection()
    col.update_one(
        {"email": user["email"]},
        {
            "$set": {
                "password_hash": hash_password(new_password),
                "reset_token": None,
                "reset_token_expires": None,
            }
        },
    )
    return True


def reset_password_with_code(email: str, code: str, new_password: str) -> bool:
    """Verify code and set new password. Returns True if successful."""
    user = get_user_by_email(email)
    if not user:
        return False
    stored = user.get("reset_code")
    expires = user.get("reset_code_expires")
    if not stored or not expires or expires < datetime.now(timezone.utc):
        return False
    if stored != code.strip():
        return False
    col = _users_collection()
    col.update_one(
        {"email": user["email"]},
        {
            "$set": {
                "password_hash": hash_password(new_password),
                "reset_code": None,
                "reset_code_expires": None,
            }
        },
    )
    return True
