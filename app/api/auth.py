import uuid
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.auth import create_token, password_matches, user_id_from_token
from app.db.engine import get_session
from app.db.identity import act_as
from app.db.models import Membership, User

router = APIRouter()
_bearer = HTTPBearer(auto_error=False)

Db = Annotated[Session, Depends(get_session)]
Config = Annotated[Settings, Depends(get_settings)]


class LoginRequest(BaseModel):
    email: str = Field(max_length=320)
    # Bounded, because hashing a huge input costs real CPU time.
    password: str = Field(max_length=1024)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class MembershipOut(BaseModel):
    workspace_id: uuid.UUID
    role: str


class MeResponse(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    memberships: list[MembershipOut]


def _unauthorised(detail: str) -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


@router.post("/login")
def login(body: LoginRequest, session: Db, settings: Config) -> TokenResponse:
    user = session.scalar(select(User).where(User.email == body.email.strip().lower()))
    # One reply for every failure, so nobody can find out which emails have accounts.
    if not password_matches(body.password, user.password_hash if user else None):
        structlog.get_logger().warning("login_failed")
        raise _unauthorised("Invalid email or password")
    secret = settings.jwt_secret.get_secret_value()
    return TokenResponse(access_token=create_token(user.id, secret, settings.access_token_minutes))


def current_user(
    session: Db,
    settings: Config,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    """The only way a route learns who is calling. Never accept a user id from the request."""
    secret = settings.jwt_secret.get_secret_value()
    user_id = user_id_from_token(credentials.credentials, secret) if credentials else None
    # Looked up every time, so a deleted user's token stops working immediately.
    user = session.get(User, user_id) if user_id else None
    if user is None:
        raise _unauthorised("Not authenticated")
    act_as(session, user.id)  # row-level security now applies to this user
    return user


@router.get("/me")
def me(user: Annotated[User, Depends(current_user)], session: Db) -> MeResponse:
    # Roles are read from the database, not the token, so a change applies on the next request.
    memberships = session.scalars(select(Membership).where(Membership.user_id == user.id))
    return MeResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        memberships=[MembershipOut(workspace_id=m.workspace_id, role=m.role) for m in memberships],
    )
