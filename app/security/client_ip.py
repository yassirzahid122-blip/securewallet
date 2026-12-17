"""The client's IP address, for rate limits and the audit log.

Behind a proxy (a hosting platform, a load balancer), the connection comes from the proxy, and the
real address is in the X-Forwarded-For header: "client, proxy1, proxy2". Each proxy
appends the address it received the request from. Only the entries that our own proxies
appended can be trusted: a client can send its own X-Forwarded-For with any address in
it, and the proxies keep it on the left. So the address is read from the right, skipping
exactly as many entries as there are trusted proxies (settings.trusted_proxy_hops).

Reading the leftmost entry instead, as "trust every proxy" settings do, would let an
attacker pick a new IP on every request and walk around the per-IP login limit.
"""

import ipaddress

from starlette.requests import HTTPConnection

from app.config import get_settings


def client_ip(request: HTTPConnection) -> str | None:
    peer = request.client.host if request.client else None
    hops = get_settings().trusted_proxy_hops
    if hops == 0:
        return peer
    # Several X-Forwarded-For headers count as one comma-separated list (RFC 9110).
    forwarded = [
        part.strip()
        for header in request.headers.getlist("x-forwarded-for")
        for part in header.split(",")
        if part.strip()
    ]
    if len(forwarded) < hops:
        return peer  # the header is missing or too short: not from our proxy
    candidate = forwarded[-hops]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return peer  # not an IP address: never store or count arbitrary text
