"""Shared FastAPI dependencies: the database session and the logged-in user."""

from typing import Annotated

from fastapi import Depends, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.db import get_session
from app.models import User
from app.repositories import users
from app.security.tokens import AccessClaims, InvalidTokenError, decode_access_token

SessionDep = Annotated[Session, Depends(get_session)]

# Reads "Authorization: Bearer <token>" and powers Swagger's Authorize button.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def _unauthorized() -> ApiError:
    return ApiError(
        status.HTTP_401_UNAUTHORIZED,
        "invalid_token",
        "Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_claims(token: Annotated[str, Depends(oauth2_scheme)]) -> AccessClaims:
    try:
        return decode_access_token(token)
    except InvalidTokenError:
        raise _unauthorized() from None


Claims = Annotated[AccessClaims, Depends(get_claims)]


def get_current_user(claims: Claims, session: SessionDep) -> User:
    user = users.get_by_id(session, claims.user_id)
    # A token from before a password change or a "log out everywhere" carries an older
    # version than the user now has, and stops working at once.
    if user is not None and user.token_version != claims.token_version:
        user = None
    # End this read-only transaction now, so the connection goes back to the pool while
    # the request waits for a thread to run the endpoint. Holding it across that wait is
    # how many parallel requests can deadlock the pool. `user` stays usable afterwards
    # because the session is made with expire_on_commit=False.
    session.commit()
    if user is None:
        raise _unauthorized()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
