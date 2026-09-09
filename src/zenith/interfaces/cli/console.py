"""`zenith admin console` — an interactive operator shell.

Why a shell rather than more flags: diagnosing a stack is a *sequence* of questions —
what is down, what does its config say, is it back yet — and each one as a separate
`docker compose run` pays container start-up, settings validation, and pool
construction again to answer a question that takes milliseconds. The container is built
once here and every command runs against it.

It reads a piped stdin as happily as a terminal, so the same session can be scripted:

    printf 'ping redis\\ninfo\\n' | zenith admin console
"""

from __future__ import annotations

import asyncio
from typing import Final

from zenith.bootstrap.container import Container
from zenith.interfaces.cli.dispatch import COMMANDS, CONSOLE_ONLY, execute, find
from zenith.interfaces.cli.output import Writer

EXIT_OK: Final = 0

BANNER: Final = """\
Zenith operator console — {role} — {env}

  {commands}
  help                  what each one does
  quit                  leave (Ctrl-D also works)
"""


async def console(container: Container, arguments: list[str], writer: Writer) -> int:
    """Read commands until the input ends or the operator leaves."""
    if arguments:
        writer.line(f"console takes no arguments; got {' '.join(arguments)}", "red")
        return 2

    writer.raw(
        BANNER.format(
            role=container.role.value,
            env=container.settings.runtime.env.value,
            commands=" ".join(command.name for command in COMMANDS),
        )
    )

    prompt = writer.paint(f"zenith({container.role.value})> ", "cyan", "bold")
    last = EXIT_OK

    while True:
        try:
            # `input` blocks; off the event loop it would freeze every background task
            # in the process, which matters the moment this console is reachable from
            # a running role rather than only from the admin one.
            typed = await asyncio.to_thread(_read, prompt, writer)
        except (EOFError, KeyboardInterrupt):
            writer.line()
            return last

        line = typed.strip()
        if not line:
            continue
        if line.startswith("#"):
            continue

        argv = line.split()
        if argv[0] in CONSOLE_ONLY:
            return last

        if find(argv[0]) is None and argv[0] not in ("help", "-h", "--help"):
            writer.line(f"unknown command: {argv[0]}", "red")
            writer.line("try `help`, or `quit` to leave.", "dim")
            continue

        try:
            last = await execute(container, argv, writer)
        except KeyboardInterrupt:
            # Interrupting a long `wait` should end that command, not the session.
            writer.line()
            writer.line("interrupted.", "dim")
        except Exception as exc:  # noqa: BLE001
            # A console that dies on one bad command loses the container it took a
            # second to build, and the operator retypes everything.
            writer.line(f"{type(exc).__name__}: {exc}", "red")
            last = 1

        writer.flush()


def _read(prompt: str, writer: Writer) -> str:
    """Prompt only when someone is there to read it."""
    return input(prompt) if writer.is_tty else input()
