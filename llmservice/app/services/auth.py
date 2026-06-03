"""Auth: password hashing, JWT, patient_id generation, reset code email."""

import random
import smtplib
import string
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.config import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

COLLECTION_USERS = "users"
RESET_CODE_EXPIRE_MINUTES = 15
RESET_CODE_LENGTH = 6


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def create_access_token(data: dict[str, Any]) -> str:
    settings = get_settings()
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)
    to_encode["exp"] = expire
    return jwt.encode(to_encode, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any] | None:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except JWTError:
        return None


def generate_patient_id() -> str:
    """Generate a unique patient id like PAT-XXXXXX (alphanumeric)."""
    part = "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
    return f"PAT-{part}"


def generate_reset_code() -> str:
    return "".join(random.choices(string.digits, k=RESET_CODE_LENGTH))


def generate_reset_token() -> str:
    """Long random token for reset link (URL-safe)."""
    return "".join(random.choices(string.ascii_letters + string.digits, k=48))


def send_reset_link_email(to_email: str, reset_link: str) -> None:
    """Send password reset link to the user's email via SMTP (e.g. Gmail)."""
    settings = get_settings()
    if not settings.smtp_user or not settings.smtp_password:
        raise ValueError("SMTP not configured: set SMTP_USER and SMTP_PASSWORD in .env")
    from_addr = settings.smtp_from or settings.smtp_user
    msg = MIMEMultipart("alternative")
    msg["Subject"] = "LLM-Therapist: Reset your password"
    msg["From"] = from_addr
    msg["To"] = to_email
    text = f"Click the link below to reset your password:\n\n{reset_link}\n\nIt expires in {RESET_CODE_EXPIRE_MINUTES} minutes."
    html = f'<p>Click the link below to reset your password:</p><p><a href="{reset_link}">{reset_link}</a></p><p>It expires in {RESET_CODE_EXPIRE_MINUTES} minutes.</p>'
    msg.attach(MIMEText(text, "plain"))
    msg.attach(MIMEText(html, "html"))
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.sendmail(from_addr, [to_email], msg.as_string())


def send_reset_code_email(to_email: str, code: str) -> None:
    """Send password reset code to the user's email (legacy)."""
    settings = get_settings()
    if not settings.smtp_user or not settings.smtp_password:
        raise ValueError("SMTP not configured: set SMTP_USER and SMTP_PASSWORD in .env")
    from_addr = settings.smtp_from or settings.smtp_user
    msg = MIMEMultipart("alternative")
    msg["Subject"] = "LLM-Therapist: Password reset code"
    msg["From"] = from_addr
    msg["To"] = to_email
    text = f"Your password reset code is: {code}\n\nIt expires in {RESET_CODE_EXPIRE_MINUTES} minutes."
    html = f"<p>Your password reset code is: <strong>{code}</strong></p><p>It expires in {RESET_CODE_EXPIRE_MINUTES} minutes.</p>"
    msg.attach(MIMEText(text, "plain"))
    msg.attach(MIMEText(html, "html"))
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.sendmail(from_addr, [to_email], msg.as_string())
