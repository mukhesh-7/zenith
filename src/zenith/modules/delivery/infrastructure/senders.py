"""Telegram and Discord adapters.

Both go through the platform fetcher rather than holding their own HTTP client, so a
notification gets the same allowlist, rate limit, timeout and failure classification as
any other outbound call. There is no second way out of this process.

Escaping is the only thing that genuinely differs between them, and getting it wrong is
not cosmetic: an unescaped model name containing `_` or `*` makes Telegram reject the
whole message with a 400, so a release with an underscore in its name would silently
never be announced.
"""

from __future__ import annotations

import re
from typing import Final

from zenith.modules.delivery.domain.entities import Channel
from zenith.platform.http.fetcher import Fetcher
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)

TELEGRAM_DOMAIN: Final = "api.telegram.org"
DISCORD_DOMAIN: Final = "discord.com"

# Telegram MarkdownV2 requires every one of these to be backslash-escaped anywhere in
# the text, including inside words. The list is from the Bot API docs, not guesswork.
_MARKDOWN_V2_SPECIALS: Final = r"_*[]()~`>#+-=|{}.!"
_MD_ESCAPE = re.compile(f"([{re.escape(_MARKDOWN_V2_SPECIALS)}])")

DISCORD_LIMIT: Final = 2000
TELEGRAM_LIMIT: Final = 4096


def escape_markdown_v2(text: str) -> str:
    return _MD_ESCAPE.sub(r"\\\1", text)


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class TelegramSender:
    """Bot API `sendMessage`.

    The token is a credential and appears in the URL path, which is how Telegram's API
    works. It is therefore never logged: the log line names the chat, never the URL.
    """

    def __init__(self, fetcher: Fetcher, *, bot_token: str, chat_id: str) -> None:
        self._fetcher = fetcher
        self._bot_token = bot_token
        self._chat_id = chat_id

    @property
    def channel(self) -> Channel:
        return Channel.TELEGRAM

    @property
    def configured(self) -> bool:
        return bool(self._bot_token and self._chat_id)

    async def send(self, *, title: str, body: str, url: str | None) -> None:
        parts = [f"*{escape_markdown_v2(title)}*", "", escape_markdown_v2(body)]
        if url:
            parts.extend(["", escape_markdown_v2(url)])
        text = _truncate("\n".join(parts), TELEGRAM_LIMIT)

        await self._fetcher.post_json(
            f"https://{TELEGRAM_DOMAIN}/bot{self._bot_token}/sendMessage",
            {
                "chat_id": self._chat_id,
                "text": text,
                "parse_mode": "MarkdownV2",
                "disable_web_page_preview": True,
            },
        )
        _log.info("delivery.sent", channel="telegram", chat=self._chat_id)


class DiscordSender:
    """Incoming webhook.

    Discord takes plain markdown and needs no escaping, but the webhook URL is itself
    the credential — anyone holding it can post to the channel — so it is redacted
    everywhere and never logged.
    """

    def __init__(self, fetcher: Fetcher, *, webhook_url: str) -> None:
        self._fetcher = fetcher
        self._webhook_url = webhook_url

    @property
    def channel(self) -> Channel:
        return Channel.DISCORD

    @property
    def configured(self) -> bool:
        return bool(self._webhook_url)

    async def send(self, *, title: str, body: str, url: str | None) -> None:
        lines = [f"**{title}**", "", body]
        if url:
            lines.extend(["", url])
        content = _truncate("\n".join(lines), DISCORD_LIMIT)

        await self._fetcher.post_json(self._webhook_url, {"content": content})
        _log.info("delivery.sent", channel="discord")


class GenericWebhookSender:
    """A plain JSON POST, for anything that is neither Telegram nor Discord.

    Deliberately unopinionated about the body shape: the receiver is someone else's
    system, and guessing at its schema would be worse than handing it the facts.
    """

    def __init__(self, fetcher: Fetcher, *, webhook_url: str) -> None:
        self._fetcher = fetcher
        self._webhook_url = webhook_url

    @property
    def channel(self) -> Channel:
        return Channel.WEBHOOK

    @property
    def configured(self) -> bool:
        return bool(self._webhook_url)

    async def send(self, *, title: str, body: str, url: str | None) -> None:
        await self._fetcher.post_json(
            self._webhook_url, {"title": title, "body": body, "url": url, "source": "zenith"}
        )
        _log.info("delivery.sent", channel="webhook")
