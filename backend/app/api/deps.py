"""
Shared dependencies for API endpoints.
"""

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app import schemas
from app.db.session import get_db
from app.core.security import BRANCHES, get_current_user, get_current_owner, get_optional_user

# Re-export for convenience
__all__ = ["get_db", "get_current_user", "get_current_owner", "get_optional_user", "current_branch", "lily_only"]


def current_branch(
    request: Request,
    db: Session = Depends(get_db),
    user: schemas.TokenData = Depends(get_current_user),
):
    """The branch this request works in, set on the session so every query is filtered by it.

    The owner may pick one per request with an X-Branch header; anyone else
    is held to their login's branch, and naming another one is refused.
    """
    branch = request.headers.get("X-Branch") or user.branch
    if branch not in BRANCHES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown branch {branch!r}.")
    if branch != user.branch and user.role != schemas.UserRole.OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This login can't work in another branch.")
    db.info["branch"] = branch
    try:
        yield branch
    finally:
        db.info.pop("branch", None)


def lily_only(user: schemas.TokenData | None = Depends(get_optional_user)):
    """Orders, tables, menu, billing, settings and analytics are Lily Cafe's: a Mary's Kitchen login is refused.

    No token passes here on purpose: each endpoint keeps its own auth (some are public,
    the print relay uses an agent key). This only turns away a valid Mary's token.
    """
    if user and user.branch != "lily":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This is Lily Cafe's; a Mary's Kitchen login can't use it.")
