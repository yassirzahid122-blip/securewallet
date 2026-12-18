"""Secure messages: each customer sees only their own conversation; admins answer."""

from collections.abc import Callable

from fastapi.testclient import TestClient

Headers = dict[str, str]


def test_a_customer_writes_and_the_bank_answers(
    client: TestClient, make_user: Callable[[str], Headers], admin: Headers
) -> None:
    ali = make_user("ali@example.com")
    sent = client.post("/messages", json={"body": "  Hello,\nmy card was declined.  "}, headers=ali)
    assert sent.status_code == 201
    assert sent.json()["body"] == "Hello,\nmy card was declined."  # line break kept

    [waiting] = client.get("/admin/messages", headers=admin).json()
    assert waiting["customer_email"] == "ali@example.com"
    assert waiting["last_from_bank"] is False
    customer = waiting["customer_id"]
    answered = client.post(
        f"/admin/messages/{customer}", json={"body": "We're looking into it."}, headers=admin
    )

    assert answered.status_code == 201
    thread = client.get("/messages", headers=ali).json()
    assert [(m["from_bank"], m["body"]) for m in thread] == [
        (False, "Hello,\nmy card was declined."),
        (True, "We're looking into it."),
    ]
    assert client.get("/admin/messages", headers=admin).json()[0]["last_from_bank"] is True


def test_customers_only_see_their_own_conversation(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    client.post("/messages", json={"body": "Private question"}, headers=ali)

    assert client.get("/messages", headers=sara).json() == []
    assert client.get("/admin/messages", headers=sara).status_code == 403
    assert client.get("/admin/messages/1", headers=sara).status_code == 403


def test_empty_and_control_character_messages_are_refused(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")

    for body in ["   ", "bell\x07", "x" * 1001]:
        assert client.post("/messages", json={"body": body}, headers=ali).status_code == 422


def test_answering_someone_who_does_not_exist_is_404(client: TestClient, admin: Headers) -> None:
    response = client.post("/admin/messages/999999", json={"body": "Hi"}, headers=admin)

    assert response.status_code == 404
