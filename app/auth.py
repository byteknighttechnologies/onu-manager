import os
import time
import hmac
import json
import base64
import secrets
import hashlib
from typing import Optional
from sqlalchemy import Column, Integer, String
from fastapi import Request, Response, HTTPException
from app.database import Base, engine, SessionLocal

SESSION_COOKIE = "onu_manager_sid"
SESSION_TTL = 86400 * 7
SECRET_KEY = os.getenv("ENCRYPTION_KEY", "onu-fallback-secret-key-2026").encode("utf-8")


class AppUser(Base):
    __tablename__ = "app_users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, index=True, nullable=False)
    password_hash = Column(String(256), nullable=False)
    role = Column(String(32), nullable=False, default="tech")


def hash_password(password: str, salt: Optional[str] = None) -> str:
    if salt is None:
        salt = secrets.token_hex(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=4096, r=8, p=1)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, expected_hex = stored_hash.split("$", 1)
    except ValueError:
        return False
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=4096, r=8, p=1)
    return hmac.compare_digest(dk.hex(), expected_hex)


def init_auth_db():
    Base.metadata.create_all(bind=engine, tables=[AppUser.__table__])
    admin_pass = os.getenv("ADMIN_PASS", "changeme123")
    db = SessionLocal()
    try:
        existing = db.query(AppUser).filter(AppUser.username == "admin").first()
        if not existing:
            db.add(AppUser(username="admin", password_hash=hash_password(admin_pass), role="admin"))
            db.commit()
    finally:
        db.close()


def authenticate_user(username: str, password: str) -> Optional[dict]:
    db = SessionLocal()
    try:
        u = db.query(AppUser).filter(AppUser.username == username.strip()).first()
        if not u or not verify_password(password, u.password_hash):
            return None
        return {"username": u.username, "role": u.role}
    finally:
        db.close()


def list_users() -> list[dict]:
    db = SessionLocal()
    try:
        rows = db.query(AppUser).order_by(AppUser.id.asc()).all()
        return [{"username": r.username, "role": r.role} for r in rows]
    finally:
        db.close()


def create_user(username: str, password: str, role: str = "tech") -> dict:
    clean_user = username.strip()
    if len(clean_user) < 2:
        raise ValueError("Username must be at least 2 characters.")
    if len(password) < 6:
        raise ValueError("Password must be at least 6 characters.")
    clean_role = role if role in ("admin", "tech") else "tech"
    db = SessionLocal()
    try:
        if db.query(AppUser).filter(AppUser.username == clean_user).first():
            raise ValueError("Username already exists.")
        u = AppUser(username=clean_user, password_hash=hash_password(password), role=clean_role)
        db.add(u)
        db.commit()
        return {"username": clean_user, "role": clean_role}
    finally:
        db.close()


def update_password(username: str, new_password: str):
    if len(new_password) < 6:
        raise ValueError("Password must be at least 6 characters.")
    db = SessionLocal()
    try:
        u = db.query(AppUser).filter(AppUser.username == username).first()
        if not u:
            raise ValueError("User not found.")
        u.password_hash = hash_password(new_password)
        db.commit()
    finally:
        db.close()


def delete_user(username: str):
    if username == "admin":
        raise ValueError("Cannot delete default admin account.")
    db = SessionLocal()
    try:
        u = db.query(AppUser).filter(AppUser.username == username).first()
        if not u:
            raise ValueError("User not found.")
        db.delete(u)
        db.commit()
    finally:
        db.close()


def _sign_payload(data: dict) -> str:
    raw = base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode("utf-8")).decode("ascii")
    sig = hmac.new(SECRET_KEY, raw.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def _verify_payload(token: str) -> Optional[dict]:
    try:
        raw, sig = token.rsplit(".", 1)
        expected = hmac.new(SECRET_KEY, raw.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
        if data.get("exp", 0) < time.time():
            return None
        return {"username": data["u"], "role": data["r"]}
    except Exception:
        return None


def create_session(user: dict, response: Response):
    token = _sign_payload({"u": user["username"], "r": user["role"], "exp": int(time.time()) + SESSION_TTL})
    response.set_cookie(key=SESSION_COOKIE, value=token, httponly=True, samesite="lax", max_age=SESSION_TTL, path="/")


def clear_session(response: Response):
    response.delete_cookie(key=SESSION_COOKIE, path="/")


def get_session_user(request: Request) -> Optional[dict]:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    return _verify_payload(token)


def require_auth(request: Request) -> dict:
    user = get_session_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


def require_admin(request: Request) -> dict:
    user = require_auth(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
