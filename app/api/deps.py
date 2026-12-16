"""Shared FastAPI dependencies: the database session and the logged-in user."""

from typing import Annotated

from fastapi import Depends, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.db import get_session
from app.models import User
from app.repositories import users
from app.security.tokens import InvalidTokenError, decode_access_token

SessionDep = Annotated[Session, Depends(get_session)]

# Reads "Authorization: Bearer <token>" and powers Swagger's Authorize button.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_current_user(token: Annotated[str, Depends(oauth2_scheme)], session: SessionDep) -> User:
    unauthorized = ApiError(
        status.HTTP_401_UNAUTHORIZED,
        "invalid_token",
        "Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        user_id = decode_access_token(token)
    except InvalidTokenError:
        raise unauthorized from None
    user = users.get_by_id(session, user_id)
    # End this read-only transaction now, so the connection goes back to the pool while
    # the request waits for a thread to run the endpoint. Holding it across that wait is
    # how many parallel requests can deadlock the pool. `user` stays usable afterwards
    # because the session is made with expire_on_commit=False.
    session.commit()
    if user is None:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
