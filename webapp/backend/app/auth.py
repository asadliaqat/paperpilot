"""Email/password authentication with server-side opaque cookie sessions."""

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from bson import ObjectId
from fastapi import Cookie, Depends, HTTPException, Response, status
from pymongo.errors import DuplicateKeyError

from app.database import get_database
from app.settings import settings

password_hasher = PasswordHasher()
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def normalize_email(email: str) -> str:
    value = email.strip().casefold()
    if len(value) > 254 or not EMAIL_RE.fullmatch(value):
        raise HTTPException(status_code=422, detail={"field": "email", "message": "Enter a valid email address."})
    return value


def _session_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hashlib.sha256(token.encode("utf-8")).hexdigest()


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_ttl_days * 24 * 60 * 60,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="strict",
        path="/",
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(settings.session_cookie_name, path="/", httponly=True, secure=settings.session_cookie_secure, samesite="strict")


def _public_user(user: dict) -> dict[str, str]:
    return {"id": str(user["_id"]), "email": user["email"]}


def _create_session(user_id: ObjectId, response: Response, now: datetime | None = None) -> None:
    database = get_database()
    if database is None:
        raise HTTPException(status_code=503, detail="Account service is unavailable until MongoDB is connected.")
    now = now or datetime.now(timezone.utc)
    token, token_hash = _session_token()
    database.sessions.insert_one({"token_hash": token_hash, "user_id": user_id, "created_at": now, "expires_at": now + timedelta(days=settings.session_ttl_days)})
    _set_cookie(response, token)


def create_account(email: str, password: str, response: Response) -> dict:
    database = get_database()
    if database is None:
        raise HTTPException(status_code=503, detail="Account service is unavailable until MongoDB is connected.")
    normalized = normalize_email(email)
    if len(password) < 8 or len(password) > 128:
        raise HTTPException(status_code=422, detail={"field": "password", "message": "Password must be 8 to 128 characters."})
    now = datetime.now(timezone.utc)
    user = {"email": normalized, "email_normalized": normalized, "password_hash": password_hasher.hash(password), "created_at": now}
    try:
        result = database.users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail={"field": "email", "message": "An account with this email already exists."})
    user["_id"] = result.inserted_id
    _create_session(result.inserted_id, response, now)
    return _public_user(user)


def sign_in(email: str, password: str, response: Response) -> dict:
    database = get_database()
    if database is None:
        raise HTTPException(status_code=503, detail="Account service is unavailable until MongoDB is connected.")
    normalized = normalize_email(email)
    user = database.users.find_one({"email_normalized": normalized})
    valid = False
    if user:
        try:
            valid = password_hasher.verify(user["password_hash"], password)
        except (VerifyMismatchError, VerificationError, InvalidHashError, KeyError):
            valid = False
    if not valid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email or password is incorrect.")
    now = datetime.now(timezone.utc)
    _create_session(user["_id"], response, now)
    return _public_user(user)

def current_user(session_token: str | None = Cookie(default=None, alias=settings.session_cookie_name)) -> dict:
    database = get_database()
    if not session_token or database is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in is required.")
    token_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()
    session = database.sessions.find_one({"token_hash": token_hash, "expires_at": {"$gt": datetime.now(timezone.utc)}})
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in is required.")
    user = database.users.find_one({"_id": session["user_id"]}, {"email": 1})
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in is required.")
    return _public_user(user)


def sign_out(session_token: str | None, response: Response) -> dict[str, bool]:
    database = get_database()
    if session_token and database is not None:
        token_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()
        database.sessions.delete_one({"token_hash": token_hash})
    _clear_cookie(response)
    return {"signed_out": True}


def owner_object_id(user_id: str) -> ObjectId:
    try:
        return ObjectId(user_id)
    except Exception:
        raise HTTPException(status_code=401, detail="Sign in is required.")


CurrentUser = Depends(current_user)
