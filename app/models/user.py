from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('user', 'support', 'admin')", name="role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Stored lower-case, so "Ali@Mail.com" and "ali@mail.com" are the same account.
    email: Mapped[str] = mapped_column(String(320), unique=True)
    # Optional. Other users only ever see a short form of it ("Sara B.", see
    # app/services/people.py) when they check who a wallet belongs to.
    full_name: Mapped[str | None] = mapped_column(String(80))
    # Only the Argon2 hash is stored, never the password itself.
    password_hash: Mapped[str] = mapped_column(String(255))
    # Only the command line (app/cli.py) can make an admin: no API route sets this.
    role: Mapped[str] = mapped_column(String(10), server_default=text("'user'"))
    # Two-factor login. The secret is stored encrypted (see app/security/totp.py). It is
    # saved at setup, but 2FA is on only once totp_enabled_at is set, after the user has
    # proved with a first code that their app has it.
    totp_secret: Mapped[str | None] = mapped_column(String(255))
    totp_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The time step of the last accepted code: a code is refused unless it is newer.
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)
    # Account lockout: wrong passwords or codes in a row, and the end of the current lock.
    failed_logins: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Copied into every access token; raising it signs the user out everywhere at once.
    token_version: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    @property
    def two_factor_enabled(self) -> bool:
        return self.totp_enabled_at is not None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def is_staff(self) -> bool:
        """Works for the bank: support answers messages, admins do everything."""
        return self.role in ("support", "admin")


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    # SHA-256 of the token: a stolen database copy cannot be used to log in.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # rotated, logout, logout_all, password_change or reuse_detected. "rotated" matters:
    # a rotated token that comes back means someone kept a copy of it.
    revoked_reason: Mapped[str | None] = mapped_column(String(20))
    # How the login was proved ("pwd" or "pwd otp"), so refreshed access tokens keep it.
    amr: Mapped[str] = mapped_column(String(20), server_default=text("'pwd'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserDevice(Base):
    """A device a user logged in from, known by a hash of its User-Agent.

    A User-Agent is easy to fake, so this is a signal for the fraud rules, not proof of
    anything. A mobile app would send its own install ID instead.
    """

    __tablename__ = "user_devices"
    __table_args__ = (
        UniqueConstraint("user_id", "fingerprint", name="uq_user_devices_user_id_fingerprint"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    fingerprint: Mapped[str] = mapped_column(String(64))
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
