"""What counts as credential-shaped, in one place.

Two callers need the same answer and must not drift apart: the log processor, which
blanks credential-shaped keys as a safety net, and the operator config view, which has
to show an operator where the service is pointing without showing it how to
authenticate as the service.

They redact differently and that difference is deliberate:

* A **log line** is shipped to a collector, indexed, and retained. Everything sensitive
  is blanked outright — a DSN in a log is a credential in a search index.
* A **config view** is read by a person who already has shell or debug access and is
  trying to answer "is it pointing at the right host". A DSN there keeps its scheme,
  host, port, and database and loses only its userinfo, because a fully blanked DSN
  answers nothing and sends the operator to `docker inspect`, which redacts nothing.
"""

from __future__ import annotations

from typing import Final
from urllib.parse import urlsplit, urlunsplit

REDACTED: Final = "«redacted»"
UNSET: Final = "«unset»"

SENSITIVE_KEY_FRAGMENTS: Final[tuple[str, ...]] = (
    "password",
    "secret",
    "token",
    "api_key",
    "apikey",
    "access_key",
    "authorization",
    "credential",
    "dsn",
    "private",
)

# Keys whose values are locators rather than secrets. They may still *carry* a secret
# in their userinfo, so they are scrubbed rather than blanked.
_LOCATOR_KEY_FRAGMENTS: Final[tuple[str, ...]] = ("dsn", "url", "uri", "endpoint")


def is_sensitive(key: str) -> bool:
    lowered = key.lower()
    return any(fragment in lowered for fragment in SENSITIVE_KEY_FRAGMENTS)


def _is_locator(key: str) -> bool:
    lowered = key.lower()
    return any(fragment in lowered for fragment in _LOCATOR_KEY_FRAGMENTS)


def scrub_url_credentials(value: str) -> str:
    """Remove userinfo from a URL, keeping everything that identifies the target.

    `postgresql+asyncpg://zenith:hunter2@db:5432/zenith`
    becomes
    `postgresql+asyncpg://«redacted»@db:5432/zenith`

    A URL that does not parse is blanked rather than returned: a value this function
    cannot reason about is a value it must not pass through.

    The whole traversal is guarded, not just `urlsplit`. `SplitResult` parses lazily —
    `.port` on `host:not-a-port` raises at *attribute access*, long after the split
    succeeded — so a guard around the split alone lets a malformed value escape as an
    exception from the middle of a config dump.
    """
    try:
        parts = urlsplit(value)
        if not parts.netloc or (parts.username is None and parts.password is None):
            return value

        host = parts.hostname or ""
        if ":" in host:  # IPv6 literals lose their brackets to `hostname`.
            host = f"[{host}]"
        port = parts.port
    except ValueError:
        return REDACTED

    netloc = f"{REDACTED}@{host}" + (f":{port}" if port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def safe_url(value: str) -> str:
    """A URL reduced to what is safe to put in an error message or a log line.

    **Scheme and host only.** Everything after the host is dropped, because a
    credential can legitimately live anywhere in it and there is no reliable way to tell
    which part is the secret:

    * Telegram puts the bot token in a *middle* path segment
      (`/bot<token>/sendMessage`).
    * Discord puts the webhook token in the *last* segment
      (`/api/webhooks/<id>/<token>`).
    * Countless APIs put it in the query string.

    Any rule that keeps "just the useful part" of the path is a rule that leaks one of
    these. The host plus the status code is enough to diagnose a failure, and it cannot
    leak a credential.
    """
    try:
        parts = urlsplit(value)
    except ValueError:
        return REDACTED
    if not parts.scheme or not parts.hostname:
        return REDACTED

    host = parts.hostname
    if ":" in host:  # IPv6 literals lose their brackets to `hostname`.
        host = f"[{host}]"
    authority = host + (f":{parts.port}" if parts.port else "")
    tail = "/…" if (parts.path.strip("/") or parts.query) else ""
    return f"{parts.scheme}://{authority}{tail}"


def redact_setting(key: str, value: object) -> str:
    """Render one configuration value for an operator to read.

    Empty is reported as unset rather than as an empty string, because "" and "not
    configured" are the same state here and the second one is what the reader means.
    """
    if value is None or value == "":
        return UNSET

    if isinstance(value, str) and _is_locator(key) and "://" in value:
        return scrub_url_credentials(value)

    if is_sensitive(key):
        return REDACTED

    if isinstance(value, bool):
        return "true" if value else "false"

    if isinstance(value, list | tuple | set | frozenset):
        return ", ".join(str(item) for item in sorted(map(str, value)))

    return str(value)
