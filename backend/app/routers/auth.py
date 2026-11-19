import secrets

from fastapi import APIRouter, Depends, Form, Query
from fastapi.responses import RedirectResponse

from app.core.config import settings
from app.db.database import Database, get_db
from app.dependencies import get_current_user
from app.gateway.errors import AppError
from app.models.auth import (
    ForgotPasswordRequest,
    GoogleIdTokenLogin,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenPair,
)
from app.models.common import Message
from app.models.user import UserOut
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenPair, status_code=201)
def register(payload: RegisterRequest, db: Database = Depends(get_db)):
    return auth_service.register(
        db, email=payload.email, password=payload.password, full_name=payload.full_name, role=payload.role or "employee"
    )


@router.post("/login", response_model=TokenPair)
def login(payload: LoginRequest, db: Database = Depends(get_db)):
    return auth_service.login(db, email=payload.email, password=payload.password)


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: Database = Depends(get_db)):
    return auth_service.refresh(db, refresh_token=payload.refresh_token)


@router.post("/logout", response_model=Message)
def logout(payload: LogoutRequest, db: Database = Depends(get_db)):
    auth_service.logout(db, refresh_token=payload.refresh_token)
    return Message(message="Logged out.")


@router.get("/me", response_model=UserOut)
def me(current_user: dict = Depends(get_current_user)):
    return current_user


@router.get("/session-policy")
def session_policy(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    """What the browser enforces for this person: sign out after this many idle minutes (null = never)."""
    from app.services import session_service
    return {"idle_timeout_minutes": session_service.idle_timeout_for(db, current_user)}


# --------------------------- Forgot / reset password ---------------------------

@router.post("/forgot-password", response_model=Message)
def forgot_password(payload: ForgotPasswordRequest, db: Database = Depends(get_db)):
    auth_service.request_password_reset(db, email=payload.email)
    # Same message whether or not the email matched an account — see
    # auth_service.request_password_reset's docstring for why.
    return Message(message="If an account exists for that email, we've sent a password reset link.")


@router.post("/reset-password", response_model=Message)
def reset_password(payload: ResetPasswordRequest, db: Database = Depends(get_db)):
    auth_service.reset_password(db, token=payload.token, new_password=payload.new_password)
    return Message(message="Your password has been updated — sign in with your new password.")


# ------------------------------- Google OAuth -------------------------------

@router.get("/google/login")
def google_login_start():
    """Redirects the browser to Google's consent screen."""
    state = secrets.token_urlsafe(16)
    return RedirectResponse(auth_service.google_authorize_url(state))


@router.get("/google/callback")
async def google_login_callback(code: str = Query(...), db: Database = Depends(get_db)):
    """
    Google redirects the browser here with `?code=...` after the user
    approves consent. Since this is a real browser navigation (not a fetch
    the SPA could read JSON from), we exchange the code for tokens here and
    then redirect the browser on to the frontend, carrying the tokens in a
    URL fragment for the SPA to pick up — see oauth_success_redirect.
    """
    try:
        tokens = await auth_service.google_login(db, code=code)
    except AppError as exc:
        return RedirectResponse(auth_service.oauth_error_redirect(exc.message))
    except Exception:
        return RedirectResponse(auth_service.oauth_error_redirect("Google sign-in failed. Please try again."))
    return RedirectResponse(auth_service.oauth_success_redirect(tokens))


@router.post("/google/token", response_model=TokenPair)
async def google_login_with_token(payload: GoogleIdTokenLogin, db: Database = Depends(get_db)):
    """
    Mobile sign-in: the Android app authenticates with Google natively
    (@react-native-google-signin/google-signin) and posts us the resulting
    ID token directly — no redirect/callback dance, so this is a plain JSON
    endpoint rather than a redirect like /google/callback above.
    """
    return await auth_service.google_login_with_id_token(db, id_token=payload.id_token)


# ------------------------------ Microsoft OAuth ------------------------------

@router.get("/microsoft/login")
def microsoft_login_start():
    state = secrets.token_urlsafe(16)
    return RedirectResponse(auth_service.microsoft_authorize_url(state))


@router.get("/microsoft/callback")
async def microsoft_login_callback(code: str = Query(...), db: Database = Depends(get_db)):
    try:
        tokens = await auth_service.microsoft_login(db, code=code)
    except AppError as exc:
        return RedirectResponse(auth_service.oauth_error_redirect(exc.message))
    except Exception:
        return RedirectResponse(auth_service.oauth_error_redirect("Microsoft sign-in failed. Please try again."))
    return RedirectResponse(auth_service.oauth_success_redirect(tokens))


# ------------------------------ Sign in with Apple ------------------------------

@router.get("/apple/login")
def apple_login_start():
    """Redirects the browser to Apple's sign-in page (or back to the app with a message if it isn't set up)."""
    if not auth_service.apple_configured():
        return RedirectResponse(auth_service.oauth_error_redirect(
            "Sign in with Apple isn't set up yet. Please use another sign-in method."))
    return RedirectResponse(auth_service.apple_authorize_url())


@router.post("/apple/callback")
async def apple_login_callback(
    code: str = Form(""),
    state: str = Form(""),
    error: str = Form(""),
    user: str = Form(""),
    db: Database = Depends(get_db),
):
    """Apple POSTs the result here (form_post). We answer 303 so the browser then GETs the SPA, with the tokens in
    the URL fragment, exactly like the Google/Microsoft flows."""
    if error or not code:
        msg = "Apple sign-in was cancelled." if error == "user_cancelled_authorize" else "Apple sign-in failed. Please try again."
        return RedirectResponse(auth_service.oauth_error_redirect(msg), status_code=303)
    try:
        tokens = await auth_service.apple_login(db, code=code, state=state, user_json=user)
    except AppError as exc:
        return RedirectResponse(auth_service.oauth_error_redirect(exc.message), status_code=303)
    except Exception:
        return RedirectResponse(auth_service.oauth_error_redirect("Apple sign-in failed. Please try again."), status_code=303)
    return RedirectResponse(auth_service.oauth_success_redirect(tokens), status_code=303)
