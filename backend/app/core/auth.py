"""HTTP Basic authentication intended for the local demo."""
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, HTTPException, Response, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import User, UserRole

ITERATIONS = 600_000
security = HTTPBasic(realm="SkillAI local demo")


def hash_password(password: str) -> str:
    if not 8 <= len(password) <= 128 or not password.isascii():
        raise ValueError("Пароль демопользователя должен содержать 8–128 символов ASCII")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    # Perform the same expensive operation for missing users and unsupported hashes.
    salt, expected, valid = bytes(16), bytes(32), False
    if stored_hash:
        try:
            algorithm, rounds, salt_hex, digest_hex = stored_hash.split("$")
            parsed_salt, parsed_digest = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
            if (algorithm == "pbkdf2_sha256" and rounds == str(ITERATIONS)
                    and len(parsed_salt) == 16 and len(parsed_digest) == 32):
                salt, expected, valid = parsed_salt, parsed_digest, True
        except ValueError:
            pass
    password_valid = 8 <= len(password) <= 128 and password.isascii()
    digest = hashlib.pbkdf2_hmac("sha256", (password if password_valid else "").encode(), salt, ITERATIONS)
    return hmac.compare_digest(digest, expected) and valid and password_valid


@dataclass(frozen=True)
class Principal:
    id: UUID
    role: UserRole
    full_name: str


def get_current_user(response: Response, credentials: HTTPBasicCredentials = Depends(security),
                     db: Session = Depends(get_db)) -> Principal:
    user = db.scalar(select(User).where(User.email == credentials.username.strip().lower()))
    if not verify_password(credentials.password, user.hashed_password if user else None) or user is None or user.blocked:
        db.rollback()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверные учётные данные",
                            headers={"WWW-Authenticate": 'Basic realm="SkillAI local demo"'})
    principal = Principal(user.id, user.role, user.full_name)
    response.headers["Cache-Control"] = "no-store"
    # Do not keep a database transaction open while the draft model is running.
    db.rollback()
    return principal


def require_hr(user: Principal = Depends(get_current_user)) -> Principal:
    if user.role != UserRole.HR:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Требуется роль HR")
    return user


def require_candidate(user: Principal = Depends(get_current_user)) -> Principal:
    if user.role != UserRole.CANDIDATE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Требуется роль кандидата")
    return user
