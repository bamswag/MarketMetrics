from typing import Optional

from fastapi import APIRouter, Query, Request, status, Depends
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.auth import _jwt_settings, create_access_token
from app.core.auth_dependencies import get_current_user
from app.core.db_dependencies import get_db
from app.core.errors import PublicHTTPException, public_message
from app.orm_models.user import UserDB
from app.schemas.users import (
    AuthMessage,
    EmailVerificationRequest,
    PasswordForgotRequest,
    PasswordResetRequest,
    Token,
    UserCreate,
    UserOut,
    UserPasswordUpdate,
    UserPreferencesUpdate,
    UserProfileUpdate,
)
from app.services.auth import (
    GoogleAuthError,
    authenticate_user,
    build_frontend_auth_redirect,
    build_google_authorization_url,
    change_user_password,
    exchange_google_code_for_userinfo,
    get_or_create_google_user,
    logout_all_user_sessions,
    register_user,
    request_password_reset,
    reset_password_with_token,
    update_user_profile,
    verify_email_token,
)


ACCOUNT_FALLBACK = "Please check your account details and try again."
ACCOUNT_ERRORS = {
    "Email already registered",
    "Display name cannot be empty.",
    "Email address cannot be empty.",
    "That email address is already in use.",
    "Enter your current password to continue.",
    "Current password is incorrect.",
    "Choose a password that is different from your current one.",
    "Password reset link is invalid or expired.",
    "Email verification link is invalid or expired.",
}
GOOGLE_ERRORS = {
    "Frontend origin is invalid.",
    "Frontend origin is not allowed.",
    "Backend origin is invalid.",
    "Google login is not configured on this server.",
    "Google login request expired. Please try again.",
    "Google login request is invalid. Please try again.",
    "Google login request expired or was already used. Please try again.",
    "Google login did not return an access token.",
    "Unable to complete Google login. Please try again.",
    "Google account email is unavailable or unverified.",
    "Google account identifier is unavailable.",
    "This MarketMetrics account is currently unavailable.",
    "This MarketMetrics account is already linked to a different Google account.",
    "Unable to link this Google account. Please try again.",
    "Agree to the Terms and Privacy Policy before creating your account.",
}

router = APIRouter(prefix="/auth", tags=["auth"])


def _request_origin(request: Request) -> str:
    forwarded_proto = request.headers.get("x-forwarded-proto")
    forwarded_host = request.headers.get("x-forwarded-host")
    scheme = (forwarded_proto or request.url.scheme).split(",")[0].strip()
    host = (
        forwarded_host
        or request.headers.get("host")
        or request.url.netloc
    ).split(",")[0].strip()
    return f"{scheme}://{host}"


@router.post("/register", response_model=UserOut, status_code=201)
def register(payload: UserCreate, db: Session = Depends(get_db)):
    try:
        raw_password = payload.password
        if hasattr(raw_password, "get_secret_value"):
            raw_password = raw_password.get_secret_value()

        user = register_user(db, payload.email, raw_password, payload.displayName)
        return user
    except ValueError as e:
        detail = public_message(e, ACCOUNT_ERRORS, ACCOUNT_FALLBACK)
        raise PublicHTTPException(status_code=400, detail=detail)


@router.post("/login", response_model=Token)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    # Swagger sends email in "username"
    user = authenticate_user(db, form_data.username, form_data.password)
    if not user:
        raise PublicHTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    secret, algorithm, expires = _jwt_settings()
    token = create_access_token(
        data={"sub": user.userID, "sv": int(user.sessionVersion or 1)},
        secret=secret,
        algorithm=algorithm,
        expires_minutes=expires,
    )
    return {"access_token": token, "token_type": "bearer"}


@router.get("/me", response_model=UserOut)
def get_me(current_user=Depends(get_current_user)):
    return current_user


@router.patch("/me", response_model=UserOut)
def update_me(
    payload: UserProfileUpdate,
    db: Session = Depends(get_db),
    current_user: UserDB = Depends(get_current_user),
):
    try:
        return update_user_profile(
            db,
            current_user,
            display_name=payload.displayName,
            email=payload.email,
        )
    except ValueError as exc:
        detail = public_message(exc, ACCOUNT_ERRORS, ACCOUNT_FALLBACK)
        raise PublicHTTPException(status_code=400, detail=detail)


@router.patch("/me/preferences", response_model=UserOut)
def update_preferences(
    payload: UserPreferencesUpdate,
    db: Session = Depends(get_db),
    current_user: UserDB = Depends(get_current_user),
):
    if payload.emailNotificationsEnabled is not None:
        current_user.emailNotificationsEnabled = payload.emailNotificationsEnabled

    if payload.riskProfile is not None:
        valid_profiles = {"conservative", "moderate", "aggressive"}
        if payload.riskProfile not in valid_profiles:
            raise PublicHTTPException(status_code=400, detail="Invalid risk profile value.")
        current_user.riskProfile = payload.riskProfile

    db.commit()
    db.refresh(current_user)
    return current_user


@router.post("/me/password", response_model=AuthMessage)
def update_password(
    payload: UserPasswordUpdate,
    db: Session = Depends(get_db),
    current_user: UserDB = Depends(get_current_user),
):
    try:
        change_user_password(
            db,
            current_user,
            current_password=payload.currentPassword,
            new_password=payload.newPassword,
        )
    except ValueError as exc:
        detail = public_message(exc, ACCOUNT_ERRORS, ACCOUNT_FALLBACK)
        raise PublicHTTPException(status_code=400, detail=detail)

    return {"message": "Password updated successfully."}


@router.post("/me/logout-all", response_model=AuthMessage)
def logout_all(
    db: Session = Depends(get_db),
    current_user: UserDB = Depends(get_current_user),
):
    logout_all_user_sessions(db, current_user)
    return {"message": "Signed out of all sessions."}


@router.post("/password/forgot", response_model=AuthMessage)
def forgot_password(payload: PasswordForgotRequest, db: Session = Depends(get_db)):
    request_password_reset(db, payload.email)
    return {
        "message": "If an account exists for that email, a password reset link has been sent.",
    }


@router.post("/password/reset", response_model=AuthMessage)
def reset_password(payload: PasswordResetRequest, db: Session = Depends(get_db)):
    try:
        reset_password_with_token(db, payload.token, payload.newPassword)
    except ValueError as exc:
        detail = public_message(exc, ACCOUNT_ERRORS, ACCOUNT_FALLBACK)
        raise PublicHTTPException(status_code=400, detail=detail)

    return {"message": "Password reset successfully."}


@router.post("/email/verify", response_model=AuthMessage)
def verify_email(payload: EmailVerificationRequest, db: Session = Depends(get_db)):
    try:
        verify_email_token(db, payload.token)
    except ValueError as exc:
        detail = public_message(exc, ACCOUNT_ERRORS, ACCOUNT_FALLBACK)
        raise PublicHTTPException(status_code=400, detail=detail)

    return {"message": "Email verified successfully."}


@router.get("/google/login")
def google_login(
    request: Request,
    return_to: str = Query(default="/", alias="returnTo"),
    intent: str = Query(default="login"),
    accepted_terms: bool = Query(default=False, alias="acceptedTerms"),
    frontend_origin: Optional[str] = Query(default=None, alias="frontendOrigin"),
    db: Session = Depends(get_db),
):
    try:
        redirect_url = build_google_authorization_url(
            db,
            return_to,
            intent=intent,
            accepted_terms=accepted_terms,
            frontend_origin=frontend_origin,
            request_origin=_request_origin(request),
        )
    except GoogleAuthError as exc:
        redirect_path = "/signup" if intent == "signup" else "/login"
        return RedirectResponse(
            url=build_frontend_auth_redirect(
                redirect_path,
                error=public_message(exc, GOOGLE_ERRORS, "Unable to complete Google login. Please try again."),
            ),
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )

    return RedirectResponse(url=redirect_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/google/callback")
async def google_callback(
    request: Request,
    code: str,
    state: str,
    db: Session = Depends(get_db),
):
    fallback_path = "/login"
    fallback_frontend_origin = None
    try:
        google_userinfo, google_state = await exchange_google_code_for_userinfo(
            code,
            state,
            db,
            request_origin=_request_origin(request),
        )
        fallback_path = "/signup" if google_state["intent"] == "signup" else "/login"
        fallback_frontend_origin = google_state.get("frontendOrigin") or None
        user, created = get_or_create_google_user(
            db,
            google_subject=google_userinfo["sub"],
            email=google_userinfo["email"],
            display_name=google_userinfo.get("name"),
            intent=str(google_state["intent"]),
            accepted_terms=bool(google_state["acceptedTerms"]),
        )
    except GoogleAuthError as exc:
        return RedirectResponse(
            url=build_frontend_auth_redirect(
                fallback_path,
                error=public_message(exc, GOOGLE_ERRORS, "Unable to complete Google login. Please try again."),
                frontend_origin=fallback_frontend_origin,
            ),
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )

    secret, algorithm, expires = _jwt_settings()
    token = create_access_token(
        data={"sub": user.userID, "sv": int(user.sessionVersion or 1)},
        secret=secret,
        algorithm=algorithm,
        expires_minutes=expires,
    )
    return RedirectResponse(
        url=build_frontend_auth_redirect(
            str(google_state["returnTo"]),
            access_token=token,
            success_message=(
                "Account created and signed in with Google."
                if created
                else None
            ),
            frontend_origin=google_state.get("frontendOrigin") or None,
        ),
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )
