from collections.abc import Callable

import pytest
from starlette.requests import Request

from app.config import Settings
from app.security import client_ip as module


def request(peer: str, *forwarded: str) -> Request:
    headers = [(b"x-forwarded-for", value.encode()) for value in forwarded]
    scope = {"type": "http", "headers": headers, "client": (peer, 50000)}
    return Request(scope)


@pytest.fixture
def hops(monkeypatch: pytest.MonkeyPatch) -> Callable[[int], None]:
    def set_hops(count: int) -> None:
        settings = Settings(_env_file=None, trusted_proxy_hops=count)
        monkeypatch.setattr(module, "get_settings", lambda: settings)

    return set_hops


def test_without_a_proxy_the_header_is_ignored(hops: Callable[[int], None]) -> None:
    hops(0)

    assert module.client_ip(request("203.0.113.9", "1.2.3.4")) == "203.0.113.9"


def test_behind_one_proxy_the_rightmost_entry_is_the_client(hops: Callable[[int], None]) -> None:
    hops(1)

    assert module.client_ip(request("10.0.0.2", "198.51.100.7")) == "198.51.100.7"


def test_a_forged_header_cannot_choose_the_ip(hops: Callable[[int], None]) -> None:
    # The attacker sends "X-Forwarded-For: 1.2.3.4"; the proxy appends their real address.
    hops(1)

    assert module.client_ip(request("10.0.0.2", "1.2.3.4, 198.51.100.7")) == "198.51.100.7"
    assert module.client_ip(request("10.0.0.2", "1.2.3.4", "198.51.100.7")) == "198.51.100.7"


def test_two_proxies_skip_one_more_entry(hops: Callable[[int], None]) -> None:
    hops(2)

    ip = module.client_ip(request("10.0.0.2", "1.2.3.4, 198.51.100.7, 172.16.0.5"))

    assert ip == "198.51.100.7"


@pytest.mark.parametrize("header", ["", "not-an-ip", "198.51.100.7; DROP TABLE users"])
def test_junk_falls_back_to_the_connection(hops: Callable[[int], None], header: str) -> None:
    hops(1)

    assert module.client_ip(request("10.0.0.2", header)) == "10.0.0.2"


def test_ipv6_is_normalised(hops: Callable[[int], None]) -> None:
    hops(1)

    assert module.client_ip(request("10.0.0.2", "2001:DB8::0:1")) == "2001:db8::1"
