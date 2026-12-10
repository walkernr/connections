from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from settings import get_settings

from api.access_requests import AccessRequestManager, sanitize_note
from api.auth import (
    AllowlistManager,
    create_access_request_token,
    create_session_token,
    generate_csrf_token,
    get_csrf_cookie_name,
    get_session_cookie_name,
    is_admin_email,
    is_auth_required,
    is_secure_cookie_env,
    verify_access_request_token,
    verify_google_id_token,
    verify_session_claims,
)
from api.dependencies import (
    enforce_auth_rate_limit,
    get_access_request_manager,
    get_allowlist_manager,
    get_current_player_id,
    verify_csrf,
)
from api.notifications import send_access_request_notification

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["Auth"])


class GoogleLoginRequest(BaseModel):
    credential: str = Field(
        ...,
        min_length=1,
        max_length=8192,
        description="Google Sign-In ID token",
    )


class AccessRequestPayload(BaseModel):
    request_token: str = Field(
        ...,
        min_length=1,
        max_length=2048,
        description="Short-lived Google-verified request token",
    )
    note: str = Field(
        "", max_length=300, description="Optional short message for the administrator"
    )


class AccessRequestResponse(BaseModel):
    status: str
    email: str
    already_requested: bool = False


class AuthConfigResponse(BaseModel):
    auth_required: bool
    google_client_id: str


class AuthMeResponse(BaseModel):
    email: str
    auth_required: bool
    is_admin: bool = False
    pending_access_requests: int = 0


def _primary_app_url(allowed_hosts: list[str]) -> str:
    for host in allowed_hosts:
        if isinstance(host, str) and host.lower().startswith("https://"):
            return host.rstrip("/")
    return ""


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
    access_request_manager: AccessRequestManager = Depends(get_access_request_manager),
):
    settings = get_settings()
    auth_required = is_auth_required(settings)
    csrf_cookie_name = get_csrf_cookie_name(settings)
    if auth_required and not request.cookies.get(csrf_cookie_name):
        ttl_seconds = settings.SESSION_TTL_DAYS * 86400
        response.set_cookie(
            key=csrf_cookie_name,
            value=generate_csrf_token(),
            max_age=ttl_seconds,
            httponly=False,
            secure=is_secure_cookie_env(settings),
            samesite="lax",
            path="/",
        )
    admin = is_admin_email(player_id, settings)
    pending_count = (
        await access_request_manager.count_pending_requests() if admin else 0
    )
    return AuthMeResponse(
        email=player_id,
        auth_required=auth_required,
        is_admin=admin,
        pending_access_requests=pending_count,
    )


@router.post("/google", response_model=AuthMeResponse)
async def login_with_google(
    payload: GoogleLoginRequest,
    response: Response,
    _: None = Depends(enforce_auth_rate_limit),
    allowlist_manager: AllowlistManager = Depends(get_allowlist_manager),
    access_request_manager: AccessRequestManager = Depends(get_access_request_manager),
):
    settings = get_settings()
    session_secret = settings.SESSION_SECRET.get_secret_value()
    if not settings.GOOGLE_OAUTH_CLIENT_ID or not session_secret:
        logger.error("Google OAuth login attempted without OAuth/session configuration")
        raise HTTPException(
            status_code=503, detail="Authentication is not configured on this server."
        )

    try:
        identity = await verify_google_id_token(
            payload.credential, settings.GOOGLE_OAUTH_CLIENT_ID
        )
    except Exception as e:  # noqa: BLE001 — reject any Google ID token verification or network error cleanly as 401
        logger.warning(f"Invalid Google ID token rejected: {e!r}")
        raise HTTPException(status_code=401, detail="Invalid Google credentials.")

    email = identity.email
    if not await allowlist_manager.is_allowed(email):
        logger.warning(f"Unauthorized sign-in attempt blocked for {email}")
        existing_request = await access_request_manager.get_request(email)
        request_status = (
            existing_request.get("status")
            if isinstance(existing_request, dict)
            else None
        )
        request_token = create_access_request_token(
            email, identity.name, session_secret, ttl_seconds=600
        )
        return JSONResponse(
            status_code=403,
            content={
                "detail": "Your account is not on the Connections access list.",
                "code": "not_allowlisted",
                "email": email,
                "name": identity.name,
                "request_status": request_status,
                "request_token": request_token,
            },
        )

    ttl_seconds = settings.SESSION_TTL_DAYS * 86400
    session_token = create_session_token(email, session_secret, ttl_seconds)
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
        key=get_csrf_cookie_name(settings),
        value=csrf_token,
        max_age=ttl_seconds,
        httponly=False,
        secure=secure_cookie,
        samesite="lax",
        path="/",
    )
    admin = is_admin_email(email, settings)
    pending_count = (
        await access_request_manager.count_pending_requests() if admin else 0
    )
    logger.info(f"User authenticated successfully: {email}")
    return AuthMeResponse(
        email=email,
        auth_required=is_auth_required(settings),
        is_admin=admin,
        pending_access_requests=pending_count,
    )


@router.post("/request-access", response_model=AccessRequestResponse)
async def request_access(
    payload: AccessRequestPayload,
    _: None = Depends(enforce_auth_rate_limit),
    allowlist_manager: AllowlistManager = Depends(get_allowlist_manager),
    access_request_manager: AccessRequestManager = Depends(get_access_request_manager),
):
    settings = get_settings()
    session_secret = settings.SESSION_SECRET.get_secret_value()
    if not session_secret:
        raise HTTPException(
            status_code=503, detail="Access requests are not configured on this server."
        )

    identity = verify_access_request_token(payload.request_token, session_secret)
    if not identity:
        raise HTTPException(
            status_code=401,
            detail="Your verification expired. Please sign in with Google again.",
        )

    if await allowlist_manager.is_allowed(identity.email):
        return AccessRequestResponse(
            status="already_approved",
            email=identity.email,
            already_requested=True,
        )

    cleaned_note = sanitize_note(payload.note, max_length=300)
    record, created_new = await access_request_manager.create_or_get_request(
        identity.email, identity.name, cleaned_note
    )

    if created_new and settings.ACCESS_REQUEST_WEBHOOK_URL:
        app_url = _primary_app_url(settings.ALLOWED_HOSTS)
        # Await best-effort delivery (5s timeout) so Cloud Run doesn't throttle CPU before delivery.
        await send_access_request_notification(
            settings.ACCESS_REQUEST_WEBHOOK_URL,
            settings.ACCESS_REQUEST_WEBHOOK_TOKEN.get_secret_value(),
            email=identity.email,
            name=identity.name,
            note=cleaned_note,
            app_url=app_url,
        )

    logger.info(
        f"Access request {'created' if created_new else 're-checked'} for {identity.email} (status={record.get('status')})"
    )
    return AccessRequestResponse(
        status=str(record.get("status") or "pending"),
        email=identity.email,
        already_requested=not created_new,
    )


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    _: None = Depends(verify_csrf),
    allowlist_manager: AllowlistManager = Depends(get_allowlist_manager),
):
    settings = get_settings()
    secure_cookie = is_secure_cookie_env(settings)
    session_cookie_name = get_session_cookie_name(settings)
    session_token = request.cookies.get(session_cookie_name)
    session_secret = settings.SESSION_SECRET.get_secret_value()

    if session_token and session_secret:
        claims = verify_session_claims(session_token, session_secret)
        if claims:
            await allowlist_manager.revoke_user_sessions(claims.email)

    response.delete_cookie(
        key=session_cookie_name,
        path="/",
        secure=secure_cookie,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        key=get_csrf_cookie_name(settings),
        path="/",
        secure=secure_cookie,
        httponly=False,
        samesite="lax",
    )
    return {"status": "signed_out"}
