"""Auth routes: signup, login, forgot-password, reset-password, me."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user
from app.config import get_settings
from app.db.users import (
    clear_reset_code,
    create_user,
    get_user_by_email,
    set_reset_token,
    reset_password_with_code,
    reset_password_with_token,
)
from app.models.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    ResetPasswordRequest,
    ResetPasswordWithTokenRequest,
    SignupRequest,
    TokenResponse,
    UserMeResponse,
)
from app.services.auth import (
    create_access_token,
    generate_reset_token,
    send_reset_link_email,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=TokenResponse)
def signup(payload: SignupRequest) -> TokenResponse:
    """Register with name, email, password. Creates a patient_id and returns a token."""
    try:
        user = create_user(payload.name, payload.email, payload.password)
    except ValueError as e:
        if "already registered" in str(e).lower():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    token = create_access_token(data={"sub": user["email"]})
    return TokenResponse(
        access_token=token,
        name=user["name"],
        email=user["email"],
        patient_id=user["patient_id"],
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest) -> TokenResponse:
    """Sign in with email and password."""
    user = get_user_by_email(payload.email)
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    token = create_access_token(data={"sub": user["email"]})
    return TokenResponse(
        access_token=token,
        name=user["name"],
        email=user["email"],
        patient_id=user["patient_id"],
    )


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest) -> dict:
    """Send a password reset link to the user's email. Always returns success to avoid email enumeration."""
    user = get_user_by_email(payload.email)
    if user:
        token = generate_reset_token()
        set_reset_token(payload.email, token)
        settings = get_settings()
        base = (settings.frontend_origin or "http://localhost:3000").rstrip("/")
        reset_link = f"{base}/reset-password?token={token}"
        try:
            send_reset_link_email(user["email"], reset_link)
        except Exception as e:
            clear_reset_code(payload.email)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Failed to send email: {e}",
            )
    return {"message": "If an account exists with this email, a reset link has been sent."}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest) -> dict:
    """Set new password using the code sent to email (legacy)."""
    if reset_password_with_code(payload.email, payload.code, payload.new_password):
        return {"message": "Password has been reset. You can log in with your new password."}
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Invalid or expired code. Please request a new code.",
    )


@router.post("/reset-password-with-token")
def reset_password_with_token_route(payload: ResetPasswordWithTokenRequest) -> dict:
    """Set new password using the token from the reset link (no email needed)."""
    if reset_password_with_token(payload.token, payload.new_password):
        return {"message": "Password has been reset. You can log in with your new password."}
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Invalid or expired link. Please request a new reset link.",
    )


@router.get("/me", response_model=UserMeResponse)
def me(current_user: UserMeResponse = Depends(get_current_user)) -> UserMeResponse:
    """Return current user name, email, patient_id. Requires Bearer token."""
    return current_user
