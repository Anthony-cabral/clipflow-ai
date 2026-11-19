from secrets import compare_digest

from fastapi import HTTPException, Request
from itsdangerous import BadData, URLSafeTimedSerializer
from redis import Redis, RedisError

from .config import auth_settings, settings

COOKIE = "clipflow_session"
SESSION_SECONDS = 12 * 3600


def signer():
    return URLSafeTimedSerializer(auth_settings().app_secret, salt="clipflow-session-v1")


def require_session(request: Request):
    try:
        if signer().loads(request.cookies.get(COOKIE, ""), max_age=SESSION_SECONDS) == "admin":
            return
    except BadData:
        pass
    raise HTTPException(401, "Inicia sesión para continuar.")


def require_action(request: Request):
    if request.headers.get("x-clipflow-action") != "1":
        raise HTTPException(403, "Solicitud no autorizada.")


def verify_password(password: str):
    # A shared installation-wide limit avoids trusting forwarded client addresses.
    client = Redis.from_url(settings().redis_url, socket_timeout=2, socket_connect_timeout=2)
    try:
        with client.pipeline() as pipe:
            attempts, _ = pipe.incr("clipflow:login").expire("clipflow:login", 60, nx=True).execute()
    except RedisError:
        raise HTTPException(503, "El inicio de sesión no está disponible temporalmente.") from None
    finally:
        client.close()
    if attempts > 15:
        raise HTTPException(429, "Demasiados intentos. Vuelve a intentarlo en un minuto.")
    if not compare_digest(password.encode(), auth_settings().admin_password.encode()):
        raise HTTPException(401, "Contraseña incorrecta.")
