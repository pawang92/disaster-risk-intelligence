"""API key boundary for private deployments; use an OIDC gateway at scale."""

import hmac
from dataclasses import dataclass

from fastapi import Header, HTTPException, status

from .config import get_settings


@dataclass(frozen=True)
class Principal:
    subject: str
    role: str


def parse_api_keys() -> dict[str, Principal]:
    """Read `role:subject=secret` entries without logging secret values."""
    entries = {}
    for item in get_settings().api_keys.split(","):
        role, separator, secret = item.strip().partition("=")
        role_name, _, subject = role.partition(":")
        if separator and role_name in {"reader", "admin"} and secret:
            entries[secret] = Principal(subject=subject or role_name, role=role_name)
    return entries


def require_role(required: str = "reader"):
    def dependency(authorization: str | None = Header(default=None)) -> Principal:
        settings = get_settings()
        if not settings.auth_required:
            return Principal(subject="local", role="admin")  # local development only
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Bearer token required")
        supplied = authorization[7:]
        principal = next(
            (principal for secret, principal in parse_api_keys().items() if hmac.compare_digest(secret, supplied)),
            None,
        )
        if principal is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid bearer token")
        if required == "admin" and principal.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
        return principal

    return dependency
