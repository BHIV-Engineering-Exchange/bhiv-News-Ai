"""BHIV Auth (`blackhole_auth`) JWT cookie and Bearer verification for FastAPI."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, Request
import jwt

REVOKED_LIFECYCLE_STATUSES = {"SUSPENDED", "WITHDRAWN", "INACTIVE", "REVOKED"}


def get_jwt_secret() -> str:
    secret = (os.getenv("JWT_SECRET") or os.getenv("JWT_SECRET_KEY") or "").strip()
    if not secret:
        raise RuntimeError(
            "JWT_SECRET (or JWT_SECRET_KEY) must be configured for BHIV Auth token verification."
        )
    return secret


def get_app_key() -> str:
    return (os.getenv("BHIV_APP_KEY") or "samachar").strip().lower()


def get_cookie_name() -> str:
    return (os.getenv("BHIV_COOKIE_NAME") or "blackhole_token").strip()


def is_strict_mode() -> bool:
    return (os.getenv("BHIV_AUTH_STRICT") or "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _extract_token(request: Request) -> Optional[str]:
    cookie_token = request.cookies.get(get_cookie_name())
    if cookie_token and cookie_token.strip():
        return cookie_token.strip()

    auth_header = request.headers.get("Authorization") or ""
    if auth_header.lower().startswith("bearer "):
        bearer_token = auth_header[7:].strip()
        if bearer_token:
            return bearer_token

    return None


def _normalize_roles(payload: Dict[str, Any]) -> List[str]:
    roles_raw = payload.get("roles")
    if isinstance(roles_raw, list):
        return [str(role).strip() for role in roles_raw if str(role).strip()]
    single_role = payload.get("role")
    if isinstance(single_role, str) and single_role.strip():
        return [single_role.strip()]
    return []


def decode_bhiv_token(token: str) -> Dict[str, Any]:
    try:
        payload = jwt.decode(token, get_jwt_secret(), algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=401, detail="Token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Invalid authentication token") from exc

    user_id = str(
        payload.get("user_id")
        or payload.get("userId")
        or payload.get("sub")
        or payload.get("id")
        or ""
    ).strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="Token missing subject/user_id")

    is_guest = bool(
        payload.get("isGuest")
        or payload.get("is_guest")
        or payload.get("guest")
        or user_id.startswith("guest_")
    )
    lifecycle_status = str(
        payload.get("lifecycle_status")
        or payload.get("lifecycleStatus")
        or "ACTIVE"
    ).strip().upper()

    if lifecycle_status in REVOKED_LIFECYCLE_STATUSES:
        raise HTTPException(
            status_code=403,
            detail={
                "error": "Account access is revoked",
                "code": "account_inactive",
            },
        )

    has_allowed_apps_claim = "allowedApps" in payload or "allowed_apps" in payload
    allowed_apps_raw = payload.get("allowedApps")
    if allowed_apps_raw is None:
        allowed_apps_raw = payload.get("allowed_apps")

    allowed_apps = (
        [str(app).strip().lower() for app in allowed_apps_raw if str(app).strip()]
        if isinstance(allowed_apps_raw, list)
        else []
    )

    if not is_guest and has_allowed_apps_claim:
        if get_app_key() not in allowed_apps:
            raise HTTPException(
                status_code=403,
                detail={
                    "error": f"User is not authorized for {get_app_key()}",
                    "code": "app_not_allowed",
                },
            )

    return {
        "user_id": user_id,
        "sub": user_id,
        "email": payload.get("email"),
        "name": payload.get("name"),
        "tenant_id": payload.get("tenant_id") or payload.get("tenantId"),
        "roles": _normalize_roles(payload),
        "allowed_apps": allowed_apps,
        "is_guest": is_guest,
        "lifecycle_status": lifecycle_status,
        "claims": payload,
    }


def get_optional_user(request: Request) -> Optional[Dict[str, Any]]:
    token = _extract_token(request)
    if not token:
        return None
    return decode_bhiv_token(token)


def require_auth(request: Request) -> Dict[str, Any]:
    token = _extract_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    return decode_bhiv_token(token)


def require_real_user(request: Request) -> Dict[str, Any]:
    user = require_auth(request)
    if user.get("is_guest"):
        raise HTTPException(
            status_code=403,
            detail={
                "error": "Sign in to continue",
                "code": "signin_required",
            },
        )
    return user


def require_read_access(request: Request) -> Optional[Dict[str, Any]]:
    """Allow guest/public reads in Option A, or require real user in Option B (BHIV_AUTH_STRICT=true)."""
    if is_strict_mode():
        return require_real_user(request)
    try:
        return get_optional_user(request)
    except HTTPException:
        return None


DEFAULT_GUPTACHAR_ROLES = {"admin", "superadmin", "guptachar", "strategic_intel", "analyst_cleared"}


def get_guptachar_allowed_roles() -> set[str]:
    raw = (os.getenv("GUPTACHAR_ALLOWED_ROLES") or "").strip()
    if not raw:
        return set(DEFAULT_GUPTACHAR_ROLES)
    return {role.strip().lower() for role in raw.split(",") if role.strip()}


def require_guptachar_clearance(request: Request) -> Dict[str, Any]:
    """Require an authenticated real user carrying explicit Guptachar clearance roles."""
    user = require_real_user(request)
    user_roles = {str(role).strip().lower() for role in user.get("roles", []) if str(role).strip()}
    if not (user_roles & get_guptachar_allowed_roles()):
        raise HTTPException(
            status_code=403,
            detail={
                "error": "Guptachar strategic clearance required",
                "code": "clearance_required",
            },
        )
    return user
