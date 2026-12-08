import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from settings import get_settings

from api.auth import (
    CSRF_COOKIE_NAME,
    AllowlistManager,
    create_session_token,
    generate_csrf_token,
    get_session_cookie_name,
    is_auth_required,
    is_secure_cookie_env,
    verify_google_id_token,
)
from api.dependencies import (
    get_allowlist_manager,
    get_current_player_id,
    verify_csrf,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["Auth"])


class GoogleLoginRequest(BaseModel):
    credential: str = Field(..., min_length=1, description="Google Sign-In ID token")


class AuthConfigResponse(BaseModel):
    auth_required: bool
    google_client_id: str


class AuthMeResponse(BaseModel):
    email: str
    auth_required: bool


@router.get("/config", response_model=AuthConfigResponse)
async def get_auth_config():
    settings = get_settings()
    return AuthConfigResponse(
        auth_required=is_auth_required(settings),
        google_client_id=settings.GOOGLE_OAUTH_CLIENT_ID,
    )


@router.get("/me", response_model=AuthMeResponse)
async def get_me(
    request: Request,
    response: Response,
    player_id: str = Depends(get_current_player_id),
):
    settings = get_settings()
    auth_required = is_auth_required(settings)
    if auth_required and not request.cookies.get(CSRF_COOKIE_NAME):
        ttl_seconds = settings.SESSION_TTL_DAYS * 86400
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=generate_csrf_token(),
            max_age=ttl_seconds,
            httponly=False,
            secure=is_secure_cookie_env(settings),
            samesite="lax",
            path="/",
        )
    return AuthMeResponse(email=player_id, auth_required=auth_required)


@router.post("/google", response_model=AuthMeResponse)
async def login_with_google(
    payload: GoogleLoginRequest,
    response: Response,
    allowlist_manager: AllowlistManager = Depends(get_allowlist_manager),
):
    settings = get_settings()
    if not settings.GOOGLE_OAUTH_CLIENT_ID or not settings.SESSION_SECRET:
        logger.error("Google OAuth login attempted without OAuth/session configuration")
        raise HTTPException(
            status_code=503, detail="Authentication is not configured on this server."
        )

    try:
        email = await verify_google_id_token(
            payload.credential, settings.GOOGLE_OAUTH_CLIENT_ID
        )
    except Exception as e:
        logger.warning(f"Invalid Google ID token rejected: {e!r}")
        raise HTTPException(status_code=401, detail="Invalid Google credentials.")

    if not await allowlist_manager.is_allowed(email):
        logger.warning(f"Unauthorized sign-in attempt blocked for {email}")
        raise HTTPException(
            status_code=403,
            detail="Your account is not on the Connections access list.",
        )

    ttl_seconds = settings.SESSION_TTL_DAYS * 86400
    session_token = create_session_token(email, settings.SESSION_SECRET, ttl_seconds)
    csrf_token = generate_csrf_token()
    secure_cookie = is_secure_cookie_env(settings)

    response.set_cookie(
        key=get_session_cookie_name(settings),
        value=session_token,
        max_age=ttl_seconds,
        httponly=True,
        secure=secure_cookie,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=ttl_seconds,
        httponly=False,
        secure=secure_cookie,
        samesite="lax",
        path="/",
    )
    logger.info(f"User authenticated successfully: {email}")
    return AuthMeResponse(email=email, auth_required=is_auth_required(settings))


@router.post("/logout")
async def logout(
    response: Response,
    _: None = Depends(verify_csrf),
):
    settings = get_settings()
    secure_cookie = is_secure_cookie_env(settings)
    response.delete_cookie(
        key=get_session_cookie_name(settings),
        path="/",
        secure=secure_cookie,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        key=CSRF_COOKIE_NAME,
        path="/",
        secure=secure_cookie,
        httponly=False,
        samesite="lax",
    )
    return {"status": "signed_out"}
