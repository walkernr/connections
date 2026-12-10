from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from settings import get_settings

from api.access_requests import (
    AccessRequestManager,
    is_valid_email,
    normalize_email,
)
from api.auth import (
    AllowlistManager,
    get_normalized_admin_emails,
    is_auth_required,
)
from api.dependencies import (
    get_access_request_manager,
    get_allowlist_manager,
    require_admin,
    verify_csrf,
)

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
    dependencies=[Depends(verify_csrf)],
)


class AccessRequestItem(BaseModel):
    email: str
    name: str = ""
    note: str = ""
    status: str = "pending"
    requested_at: str = ""


class AdminAccessOverview(BaseModel):
    pending_requests: list[AccessRequestItem]
    allowed_emails: list[str]
    admin_emails: list[str]
    bootstrap_emails: list[str]
    auth_required: bool


class AdminEmailAction(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)


class AdminActionResponse(BaseModel):
    status: str
    email: str


@router.get("/access", response_model=AdminAccessOverview)
async def get_access_overview(
    _: str = Depends(require_admin),
    allowlist_manager: AllowlistManager = Depends(get_allowlist_manager),
    access_request_manager: AccessRequestManager = Depends(get_access_request_manager),
):
    settings = get_settings()
    allowed = sorted(await allowlist_manager.get_allowed_emails(force_refresh=True))
    pending_raw = await access_request_manager.list_pending_requests()
    pending = [
        AccessRequestItem(
            email=str(item.get("email", "")),
            name=str(item.get("name", "")),
            note=str(item.get("note", "")),
            status=str(item.get("status", "pending")),
            requested_at=str(item.get("requested_at", "")),
        )
        for item in pending_raw
        if item.get("email")
    ]
    return AdminAccessOverview(
        pending_requests=pending,
        allowed_emails=allowed,
        admin_emails=sorted(get_normalized_admin_emails(settings)),
        bootstrap_emails=sorted(allowlist_manager.bootstrap_emails),
        auth_required=is_auth_required(settings),
    )


@router.post("/access/approve", response_model=AdminActionResponse)
async def approve_access(
    payload: AdminEmailAction,
    admin_email: str = Depends(require_admin),
    _: None = Depends(verify_csrf),
    allowlist_manager: AllowlistManager = Depends(get_allowlist_manager),
    access_request_manager: AccessRequestManager = Depends(get_access_request_manager),
):
    email = normalize_email(payload.email)
    if not is_valid_email(email):
        raise HTTPException(
            status_code=400, detail="Please enter a valid email address."
        )

    await allowlist_manager.add_allowed_email(email)
    await access_request_manager.update_status(
        email, "approved", reviewed_by=admin_email
    )
    logger.info(f"Admin {admin_email} approved access for {email}")
    return AdminActionResponse(status="approved", email=email)


@router.post("/access/deny", response_model=AdminActionResponse)
async def deny_access(
    payload: AdminEmailAction,
    admin_email: str = Depends(require_admin),
    _: None = Depends(verify_csrf),
    access_request_manager: AccessRequestManager = Depends(get_access_request_manager),
):
    email = normalize_email(payload.email)
    if not is_valid_email(email):
        raise HTTPException(
            status_code=400, detail="Please enter a valid email address."
        )

    await access_request_manager.update_status(email, "denied", reviewed_by=admin_email)
    logger.info(f"Admin {admin_email} denied access request for {email}")
    return AdminActionResponse(status="denied", email=email)


@router.post("/access/remove", response_model=AdminActionResponse)
async def remove_access(
    payload: AdminEmailAction,
    admin_email: str = Depends(require_admin),
    _: None = Depends(verify_csrf),
    allowlist_manager: AllowlistManager = Depends(get_allowlist_manager),
):
    settings = get_settings()
    email = normalize_email(payload.email)
    if not is_valid_email(email):
        raise HTTPException(
            status_code=400, detail="Please enter a valid email address."
        )

    protected = get_normalized_admin_emails(settings) | allowlist_manager.bootstrap_emails
    if email in protected or email == normalize_email(admin_email):
        raise HTTPException(
            status_code=400,
            detail="Admin and bootstrap owner accounts cannot be removed from the app.",
        )

    await allowlist_manager.remove_allowed_email(email)
    logger.info(f"Admin {admin_email} removed access for {email}")
    return AdminActionResponse(status="removed", email=email)
