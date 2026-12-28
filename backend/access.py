"""Optional local sessions. Keep anonymous operation for trusted LAN deployments."""
import secrets
import time
from collections import deque

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, SecretStr

from config import settings

router = APIRouter(prefix="/api/v1/session")
sessions: dict[str, tuple[str, float]] = {}
attempts: dict[str, deque] = {}


def role(request):
    if not settings.admin_token:
        return "admin"
    name, expires = sessions.get(request.cookies.get("dashboard", ""), ("", 0))
    return name if time.monotonic() < expires else ""


def allowed(request):
    path = request.url.path
    if not path.startswith("/api/") or path in ("/api/v1/session", "/api/v1/health"):
        return True
    user = role(request)
    if user == "admin":
        return True
    if user != "control":
        return False
    if "/androidtv/" in path:
        return path in ("/api/v1/androidtv/key", "/api/v1/androidtv/status", "/api/v1/androidtv/text")
    return path not in {"/api/v1/connect", "/api/v1/command", "/api/v1/preferences/theme", "/api/v1/session/revoke"}


class Login(BaseModel):
    token: SecretStr


@router.get("")
def current(request: Request):
    return {"role": role(request), "protected": bool(settings.admin_token)}


@router.post("")
async def login(request: Request, response: Response, body: Login):
    now = time.monotonic()
    history = attempts.setdefault(request.client.host, deque(maxlen=10))
    if len(history) == 10 and now - history[0] < 60:
        raise HTTPException(429, "Wait a minute")
    token = body.token.get_secret_value().encode()
    for name, key in (("admin", settings.admin_token), ("control", settings.viewer_token)):
        if key and secrets.compare_digest(key.encode(), token):
            sid = secrets.token_urlsafe(32)
            if len(sessions) >= 64:
                sessions.pop(next(iter(sessions)))
            sessions[sid] = (name, now + 86400 * 30)
            response.set_cookie("dashboard", sid, max_age=86400 * 30, httponly=True,
                                secure=request.url.scheme == "https", samesite="strict")
            return {"role": name}
    history.append(now)
    raise HTTPException(401, "Invalid access token")


@router.post("/revoke")
async def revoke():
    sessions.clear()
    return {"ok": True}


@router.delete("")
async def logout(request: Request, response: Response):
    sessions.pop(request.cookies.get("dashboard", ""), None)
    response.delete_cookie("dashboard")
    return {"ok": True}
