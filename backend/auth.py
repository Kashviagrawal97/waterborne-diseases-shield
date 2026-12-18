"""
Login + role checks.
- Passwords are stored as salted PBKDF2-SHA256 hashes (never as plain text).
- After login the server returns a signed JWT token; the frontend sends it with every request.
- require_roles(...) protects a route so only the listed roles can use it.
Set JWT_SECRET in .env for any real use.
"""
import os
import hmac
import hashlib
import secrets
import datetime

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))
except ImportError:
    pass

from backend.database import get_db, User

SECRET = os.environ.get("JWT_SECRET", "dev-only-secret-change-me-in-env-file-0123456789")
TOKEN_HOURS = 12                 # login lasts 12 hours for everyone ...
ADMIN_TOKEN_HOURS = 2             # ... except the admin, who can change every account
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$")
        test = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000)
        return hmac.compare_digest(test.hex(), digest)
    except Exception:
        return False


def create_token(user: User) -> str:
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "exp": datetime.datetime.utcnow() + datetime.timedelta(
            hours=ADMIN_TOKEN_HOURS if user.role == "admin" else TOKEN_HOURS),
    }
    return jwt.encode(payload, SECRET, algorithm="HS256")


def _user_from_token(token: str, db: Session):
    try:
        data = jwt.decode(token, SECRET, algorithms=["HS256"])
        user = db.get(User, int(data["sub"]))
    except Exception:
        return None
    return user if user and user.is_active else None


def get_current_user(creds: HTTPAuthorizationCredentials = Depends(_bearer),
                     db: Session = Depends(get_db)) -> User:
    if creds is None:
        raise HTTPException(status_code=401, detail="Please log in")
    user = _user_from_token(creds.credentials, db)
    if user is None:
        raise HTTPException(status_code=401, detail="Session expired. Please log in again")
    return user


def get_optional_user(creds: HTTPAuthorizationCredentials = Depends(_bearer),
                      db: Session = Depends(get_db)):
    return _user_from_token(creds.credentials, db) if creds else None


def require_roles(*roles):
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="You do not have permission to do this")
        return user
    return checker