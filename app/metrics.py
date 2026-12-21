"""Prometheus metrics: what Grafana graphs.

Two kinds: request metrics (how many, how fast, which errors) recorded by the request
middleware for every route, and a few business counters (money moved, checks reviewed,
fraud alerts, failed logins) recorded where those things happen, after the commit.

Labels are kept to small fixed sets. A route is labelled by its template
("/wallets/{wallet_id}"), never the real path: one series per wallet id would grow
without end and slow Prometheus down (a "cardinality explosion"). Money is counted in
centimes, like everywhere else.
"""

from prometheus_client import Counter, Gauge, Histogram

REQUESTS = Counter(
    "securewallet_http_requests_total",
    "HTTP requests answered, by route template and status code",
    ["method", "route", "status"],
)
LATENCY = Histogram(
    "securewallet_http_request_duration_seconds",
    "Time to answer a request (for /events: to open the stream)",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)
MONEY_MOVED = Counter(
    "securewallet_money_moved_centimes_total",
    "Centimes moved between customers' wallets, by kind of movement",
    ["kind"],
)
MOVEMENTS = Counter(
    "securewallet_movements_total", "Money movements written to the ledger", ["kind"]
)
CHECKS_REVIEWED = Counter(
    "securewallet_checks_reviewed_total", "Check deposits reviewed, by outcome", ["outcome"]
)
FRAUD_ALERTS = Counter("securewallet_fraud_alerts_total", "Fraud alerts raised, by rule", ["rule"])
SECURITY_EVENTS = Counter(
    "securewallet_security_events_total",
    "Failed logins, account lockouts and stolen refresh tokens caught",
    ["event"],
)
LIVE_STREAMS = Gauge("securewallet_live_streams", "Live event streams open right now")


def money_moved(kind: str, amount: int) -> None:
    MOVEMENTS.labels(kind).inc()
    MONEY_MOVED.labels(kind).inc(amount)


# Every known label starts at 0. Otherwise a series first appears already at 1, and
# Prometheus's increase() and rate() can't see that first event: there's no earlier value
# to compare with. The first fraud alert of the day is the one that must show up.
for _kind in ("transfer", "deposit", "card"):
    MOVEMENTS.labels(_kind)
    MONEY_MOVED.labels(_kind)
for _outcome in ("approved", "rejected"):
    CHECKS_REVIEWED.labels(_outcome)
for _rule in ("velocity", "unusual_amount", "new_device_large_transfer"):
    FRAUD_ALERTS.labels(_rule)
for _event in (
    "login_failed",
    "password_change_failed",
    "account_locked",
    "refresh_token_reused",
):
    SECURITY_EVENTS.labels(_event)
