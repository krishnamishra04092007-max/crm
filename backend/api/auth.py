"""Health, CAPTCHA, and session authentication routes."""
from __future__ import annotations

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from ..policy.pdp import is_demo_switch_allowed
from ..policy.pep import (
    SESSION_COOKIE_NAME,
    extract_session,
    generate_captcha_challenge,
    get_health_status,
    verify_role_credentials,
)

router = APIRouter(tags=["auth"])


@router.get("/api/health")
async def health():
    return await get_health_status()


@router.get("/api/auth/captcha")
def auth_captcha():
    return generate_captcha_challenge()


@router.post("/api/auth/verify")
async def auth_verify(request: Request):
    try:
        body = await request.json()
        result = verify_role_credentials(
            role=str(body.get("role") or ""),
            operator_id=str(body.get("operator_id") or ""),
            pin=str(body.get("pin") or ""),
            captcha_input=str(body.get("captcha_input") or ""),
            captcha_token=str(body.get("captcha_token") or ""),
            quick_switch=bool(body.get("quick_switch", False)),
        )
        if not result.get("verified") or not result.get("session_token"):
            status_code = int(result.pop("status_code", 401))
            return JSONResponse(result, status_code=status_code)

        resp = JSONResponse(result)
        resp.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=result["session_token"],
            httponly=True,
            samesite="lax",
            path="/",
            max_age=3600 * 8,
        )
        return resp
    except Exception as exc:
        return JSONResponse({"verified": False, "reason": str(exc)}, status_code=400)


@router.delete("/api/auth/verify")
def auth_signout():
    resp = JSONResponse({"signedOut": True})
    resp.delete_cookie(key=SESSION_COOKIE_NAME, path="/", httponly=True, samesite="lax")
    return resp


@router.get("/api/auth/session")
def auth_session(request: Request, authorization: str | None = Header(default=None)):
    session = extract_session(
        authorization=authorization,
        cookie_token=request.cookies.get(SESSION_COOKIE_NAME),
    )
    allow_demo_switch = is_demo_switch_allowed()
    if not session:
        return JSONResponse({"authenticated": False, "allow_demo_switch": allow_demo_switch}, status_code=401)
    return {"authenticated": True, "session": session, "allow_demo_switch": allow_demo_switch}
