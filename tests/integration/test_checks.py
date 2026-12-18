"""Mobile check deposits: photos in, pending until an admin approves, credited once."""

import io
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text

from app import db
from app.services import checks

Headers = dict[str, str]


def photo(colour: str = "white", fmt: str = "PNG", exif: bytes | None = None) -> bytes:
    """A small image standing in for a photo of a check. Each colour is a different 'check'."""
    image = Image.new("RGB", (400, 180), colour)
    out = io.BytesIO()
    if exif is not None:
        image.save(out, format=fmt, exif=exif)
    else:
        image.save(out, format=fmt)
    return out.getvalue()


def deposit(
    client: TestClient,
    headers: Headers,
    wallet_id: int,
    amount: object = 150_000,
    front: bytes | None = None,
    back: bytes | None = None,
) -> httpx.Response:
    return client.post(
        "/checks",
        data={"wallet_id": str(wallet_id), "amount": str(amount)},
        files={
            "front": ("front.png", front if front is not None else photo(), "image/png"),
            "back": ("back.png", back if back is not None else photo("gray"), "image/png"),
        },
        headers=headers,
    )


def _wallet(client: TestClient, headers: Headers) -> int:
    return int(client.post("/wallets", json={"currency": "MAD"}, headers=headers).json()["id"])


def _balance(client: TestClient, headers: Headers, wallet_id: int) -> int:
    return int(client.get(f"/wallets/{wallet_id}", headers=headers).json()["balance"])


@pytest.fixture
def ali(make_user: Callable[[str], Headers]) -> Headers:
    return make_user("ali@example.com")


def test_a_deposited_check_is_pending_and_adds_nothing_yet(
    client: TestClient, ali: Headers
) -> None:
    wallet = _wallet(client, ali)

    response = deposit(client, ali, wallet)

    assert response.status_code == 201
    assert response.json()["status"] == "pending"
    assert _balance(client, ali, wallet) == 0
    [listed] = client.get("/checks", headers=ali).json()
    assert listed["id"] == response.json()["id"]


def test_photos_are_stored_as_fresh_jpegs_without_metadata(
    client: TestClient, ali: Headers
) -> None:
    # A phone JPEG with EXIF data, such as where the photo was taken.
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # camera make
    exif[0x8825] = {2: (33.0, 35.0, 0.0)}  # GPS latitude
    original = photo(fmt="JPEG", exif=exif.tobytes())
    check_id = deposit(client, ali, _wallet(client, ali), front=original).json()["id"]

    stored = client.get(f"/checks/{check_id}/front", headers=ali)

    assert stored.status_code == 200
    assert stored.headers["content-type"] == "image/jpeg"
    assert stored.headers["x-content-type-options"] == "nosniff"
    with Image.open(io.BytesIO(stored.content)) as image:
        assert image.format == "JPEG"
        assert not image.getexif()  # no camera, no GPS


@pytest.mark.parametrize(
    "fake",
    [
        b"<script>alert(1)</script>",
        b"%PDF-1.7 not a photo",
        b"\x89PNG\r\n\x1a\n but then nothing",  # PNG magic bytes, broken file
    ],
)
def test_files_that_are_not_real_images_are_refused(
    client: TestClient, ali: Headers, fake: bytes
) -> None:
    response = deposit(client, ali, _wallet(client, ali), front=fake)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "bad_photo"
    assert client.get("/checks", headers=ali).json() == []


def test_gif_is_refused(client: TestClient, ali: Headers) -> None:
    response = deposit(client, ali, _wallet(client, ali), front=photo(fmt="GIF"))

    assert response.status_code == 422


def test_a_photo_over_5_mb_is_refused(client: TestClient, ali: Headers) -> None:
    response = deposit(client, ali, _wallet(client, ali), front=b"x" * (5 * 1024 * 1024 + 1))

    assert response.status_code == 413


@pytest.mark.parametrize("amount", [0, -100, "12.50", checks.MAX_CHECK_AMOUNT + 1])
def test_bad_amounts_are_refused(client: TestClient, ali: Headers, amount: object) -> None:
    assert deposit(client, ali, _wallet(client, ali), amount=amount).status_code == 422


def test_the_same_check_cannot_be_deposited_twice(client: TestClient, ali: Headers) -> None:
    wallet = _wallet(client, ali)
    assert deposit(client, ali, wallet).status_code == 201

    again = deposit(client, ali, wallet)

    assert again.status_code == 409
    assert again.json()["error"]["code"] == "duplicate_check"


def test_nobody_else_sees_your_check_or_deposits_to_your_account(
    client: TestClient, ali: Headers, make_user: Callable[[str], Headers]
) -> None:
    wallet = _wallet(client, ali)
    check_id = deposit(client, ali, wallet).json()["id"]
    sara = make_user("sara@example.com")

    assert client.get(f"/checks/{check_id}/front", headers=sara).status_code == 404
    assert client.get("/checks", headers=sara).json() == []
    assert deposit(client, sara, wallet, front=photo("red")).status_code == 404


def test_customers_cannot_use_the_admin_check_routes(client: TestClient, ali: Headers) -> None:
    assert client.get("/admin/checks", headers=ali).status_code == 403
    assert client.post("/admin/checks/1/approve", headers=ali).status_code == 403


def test_approving_credits_the_account_once(
    client: TestClient, ali: Headers, admin: Headers
) -> None:
    wallet = _wallet(client, ali)
    check_id = deposit(client, ali, wallet, amount=150_000).json()["id"]
    [pending] = client.get("/admin/checks", headers=admin).json()
    assert pending["user_email"] == "ali@example.com"
    assert client.get(f"/admin/checks/{check_id}/back", headers=admin).status_code == 200

    approved = client.post(f"/admin/checks/{check_id}/approve", headers=admin)
    again = client.post(f"/admin/checks/{check_id}/approve", headers=admin)
    reject_after = client.post(
        f"/admin/checks/{check_id}/reject", json={"reason": "Too late"}, headers=admin
    )

    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert again.status_code == reject_after.status_code == 409
    assert _balance(client, ali, wallet) == 150_000
    [credit] = client.get(f"/wallets/{wallet}/history", headers=ali).json()
    assert credit["kind"] == "deposit"
    assert credit["note"] == f"Mobile check deposit #{check_id}"


def test_two_approvals_at_the_same_moment_credit_once(
    live_server: str, client: TestClient, ali: Headers, admin: Headers
) -> None:
    wallet = _wallet(client, ali)
    check_id = deposit(client, ali, wallet, amount=150_000).json()["id"]

    def approve(_: int) -> int:
        return httpx.post(
            f"{live_server}/admin/checks/{check_id}/approve", headers=admin, timeout=30
        ).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(approve, range(8)))

    assert sorted(codes) == [200] + [409] * 7
    assert _balance(client, ali, wallet) == 150_000
    with db.get_engine().connect() as connection:
        assert connection.scalar(text("SELECT sum(amount) FROM ledger_entries")) == 0


def test_a_rejected_check_moves_no_money_and_can_be_sent_again(
    client: TestClient, ali: Headers, admin: Headers
) -> None:
    wallet = _wallet(client, ali)
    check_id = deposit(client, ali, wallet).json()["id"]

    rejected = client.post(
        f"/admin/checks/{check_id}/reject", json={"reason": "The photo is blurry"}, headers=admin
    )

    assert rejected.status_code == 200
    [mine] = client.get("/checks", headers=ali).json()
    assert mine["status"] == "rejected"
    assert mine["rejection_reason"] == "The photo is blurry"
    assert _balance(client, ali, wallet) == 0
    # A clearer photo of the same check is accepted: the rejected one no longer counts.
    assert deposit(client, ali, wallet).status_code == 201
