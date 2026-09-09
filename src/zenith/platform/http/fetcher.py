"""Outbound HTTP, with the policies that make it safe to run unattended.

Every outbound call passes through here in a fixed order, and the order is the point:

    allowlist → rate limit → timeout → request → classify → retry

* **Allowlist first**, because a request to a host nobody authorised should never be
  attempted, not merely retried carefully. It is the cheapest check and the only one
  that is a security control rather than a politeness one.
* **Rate limit before the timeout clock starts**, so waiting for a token is not counted
  as the server being slow.
* **Classify before retrying.** Retrying a 404 burns the budget a 503 needs, and
  retrying a 401 forever is how an account gets blocked. → Failure Taxonomy.

Not built here, and deliberately: the circuit breaker and the *distributed* token
bucket. One connector cannot exercise either, and Phase 4 owns both. → ADR-0023.
"""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from types import TracebackType
from urllib.parse import urlsplit

import httpx

from zenith.shared.kernel.clock import Clock
from zenith.shared.kernel.errors import (
    PermanentError,
    ThrottledError,
    TransientError,
    ZenithError,
)
from zenith.shared.kernel.redaction import safe_url
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)

_RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})
_THROTTLE_STATUS = frozenset({429})
_CLIENT_ERROR_FLOOR = 400
_SERVER_ERROR_FLOOR = 500

DEFAULT_TIMEOUT_S = 20.0
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BACKOFF_BASE_S = 0.5
DEFAULT_BACKOFF_CAP_S = 8.0
MAX_RESPONSE_BYTES = 8 * 1024 * 1024


class EgressDeniedError(PermanentError):
    """A host nobody registered. Never retried: the answer will not change."""

    code = "egress_denied"


@dataclass(frozen=True, slots=True)
class FetchResult:
    url: str
    status: int
    body: bytes
    content_type: str | None
    attempts: int

    @property
    def is_json(self) -> bool:
        return bool(self.content_type and "json" in self.content_type)


class RateLimiter:
    """A token bucket, per host, in this process.

    Explicitly *not* distributed. Two replicas polling the same source will each hold
    their own bucket and together exceed the declared rate — which is exactly why the
    distributed bucket is Phase 4 work and why this class says so out loud rather than
    looking like it already solved the problem.
    """

    def __init__(self, *, rate_per_minute: int, burst: int | None = None) -> None:
        if rate_per_minute <= 0:
            msg = "rate_per_minute must be positive"
            raise ValueError(msg)
        self._interval = 60.0 / rate_per_minute
        self._capacity = float(burst if burst is not None else max(1, rate_per_minute // 10))
        self._tokens = self._capacity
        self._updated = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> float:
        """Block until a token is free. Returns how long it waited, for logging."""
        async with self._lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            if self._updated == 0.0:
                self._updated = now
            self._tokens = min(
                self._capacity, self._tokens + (now - self._updated) / self._interval
            )
            self._updated = now

            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return 0.0

            wait = (1.0 - self._tokens) * self._interval
            await asyncio.sleep(wait)
            self._tokens = 0.0
            self._updated = loop.time()
            return wait


class Fetcher:
    """The platform fetcher. Connectors receive one; they never build a client."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        allowlist: frozenset[str],
        clock: Clock,
        limiter: RateLimiter | None = None,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        backoff_base_s: float = DEFAULT_BACKOFF_BASE_S,
        backoff_cap_s: float = DEFAULT_BACKOFF_CAP_S,
        max_bytes: int = MAX_RESPONSE_BYTES,
    ) -> None:
        self._client = client
        self._allowlist = allowlist
        self._clock = clock
        self._limiter = limiter
        self._max_attempts = max(1, max_attempts)
        self._backoff_base_s = backoff_base_s
        self._backoff_cap_s = backoff_cap_s
        self._max_bytes = max_bytes

    def permits(self, url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        if not host:
            return False
        # A suffix match, anchored on a dot, so "evil-huggingface.co" does not pass a
        # check written for "huggingface.co".
        return any(host == allowed or host.endswith(f".{allowed}") for allowed in self._allowlist)

    async def post_json(
        self,
        url: str,
        payload: dict[str, object],
        *,
        headers: dict[str, str] | None = None,
    ) -> FetchResult:
        """POST a JSON body. Used by outbound notifications.

        Shares the whole policy chain with GET — allowlist, rate limit, timeout,
        classification, retry — because a delivery webhook is an outbound call like any
        other and the reason the chain exists does not change with the verb.

        Retry is safe here only because every caller is idempotent at the application
        level: the delivery log refuses to send the same release to the same channel
        twice, so a retried POST that actually succeeded the first time cannot produce a
        duplicate message.
        """
        return await self._request("POST", url, json=payload, headers=headers)

    async def get_json_bytes(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> FetchResult:
        """GET returning raw bytes.

        Bytes, not a parsed object, because the caller must persist the capture before
        anything parses it (ADR-0013). Handing back parsed JSON would make it possible
        to skip that step, so this method does not offer the option.
        """
        return await self._request("GET", url, params=params, headers=headers)

    async def _request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        json: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
    ) -> FetchResult:
        if not self.permits(url):
            msg = (
                f"egress to {urlsplit(url).hostname!r} is not permitted; "
                "a caller may only reach a domain it declares"
            )
            raise EgressDeniedError(msg, safe_message="That destination is not permitted.")

        last_error: ZenithError | None = None
        for attempt in range(1, self._max_attempts + 1):
            if self._limiter is not None:
                waited = await self._limiter.acquire()
                if waited > 0:
                    _log.debug("http.rate_limited", url=safe_url(url), waited_s=round(waited, 3))

            try:
                response = await self._client.request(
                    method, url, params=params, json=json, headers=headers
                )
            except httpx.TimeoutException as exc:
                last_error = TransientError(f"timeout fetching {safe_url(url)}: {exc}")
            except httpx.HTTPError as exc:
                last_error = TransientError(f"transport error fetching {safe_url(url)}: {exc}")
            else:
                classified = self._classify(url, response)
                if classified is None:
                    body = response.content[: self._max_bytes]
                    if len(response.content) > self._max_bytes:
                        _log.warning(
                            "http.response_truncated",
                            url=safe_url(url),
                            bytes=len(response.content),
                            cap=self._max_bytes,
                        )
                    return FetchResult(
                        # The redacted form: nothing downstream needs the credential
                        # back, and a raw URL held in a result is a raw URL waiting to
                        # be logged by a caller who did not know it carried a secret.
                        url=safe_url(url),
                        status=response.status_code,
                        body=body,
                        content_type=response.headers.get("content-type"),
                        attempts=attempt,
                    )
                last_error = classified

            if not last_error.failure_class.is_retryable or attempt == self._max_attempts:
                raise last_error

            await asyncio.sleep(self._delay_for(attempt, last_error))

        raise (
            last_error
            if last_error is not None
            else TransientError(f"no attempt made for {safe_url(url)}")
        )

    def _classify(self, url: str, response: httpx.Response) -> ZenithError | None:
        """Turn a status code into a failure class, or None when the response is good."""
        status = response.status_code
        if status < _CLIENT_ERROR_FLOOR:
            return None

        if status in _THROTTLE_STATUS:
            retry_after = _retry_after_seconds(response.headers.get("retry-after"))
            return ThrottledError(f"{safe_url(url)} returned {status}", retry_after_s=retry_after)
        if status in _RETRYABLE_STATUS or status >= _SERVER_ERROR_FLOOR:
            return TransientError(f"{safe_url(url)} returned {status}")
        # 401, 403, 404, 410: the answer will not change on a retry, and hammering an
        # endpoint that said no is how a source starts blocking us outright.
        return PermanentError(f"{safe_url(url)} returned {status}")

    def _delay_for(self, attempt: int, error: ZenithError) -> float:
        if isinstance(error, ThrottledError) and error.retry_after_s is not None:
            return min(error.retry_after_s, self._backoff_cap_s)
        # Full jitter. Without it, every connector that failed on the same blip retries
        # in lockstep and reproduces the load that caused the failure.
        ceiling = min(self._backoff_cap_s, self._backoff_base_s * (2 ** (attempt - 1)))
        return random.uniform(0.0, ceiling)  # noqa: S311

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> Fetcher:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()


def _retry_after_seconds(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        return max(0.0, float(raw.strip()))
    except ValueError:
        # The HTTP-date form is legal and rare; treating it as absent falls back to
        # jittered backoff rather than guessing at a clock skew.
        return None


def build_fetcher(
    *,
    allowlist: frozenset[str],
    clock: Clock,
    user_agent: str,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    rate_per_minute: int = 60,
    auth_token: str | None = None,
) -> Fetcher:
    """Construct the fetcher. Called only from the composition root (R7)."""
    headers = {"User-Agent": user_agent, "Accept": "application/json"}
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"
    client = httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_s),
        headers=headers,
        follow_redirects=True,
        limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
    )
    return Fetcher(
        client,
        allowlist=allowlist,
        clock=clock,
        limiter=RateLimiter(rate_per_minute=rate_per_minute),
    )
