"""One token check, shared by REST and MCP."""
import hashlib

from sqlalchemy import select

from .db import User


def sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def user_for_token(s, header: str) -> User | None:
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return s.scalar(select(User).where(User.token_hash == sha(token.strip())))
