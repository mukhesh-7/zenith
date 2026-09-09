"""`config` — the effective configuration, credentials removed.

The question this exists to answer is not "what does `.env` say" but "what did this
*running process* actually load". Those differ whenever a shell variable shadows the
file, a Compose `environment:` block overrides both, or a default quietly applies
because the variable name was misspelled — and every one of those has to be diagnosed
against the process, not against a file on someone's laptop.
"""

from __future__ import annotations

from zenith.bootstrap.container import Container
from zenith.interfaces.cli.output import Writer
from zenith.shared.config.settings import SettingView

EXIT_OK = 0
EXIT_USAGE = 2


async def config(container: Container, arguments: list[str], writer: Writer) -> int:
    show_defaults = False
    sections: list[str] = []

    for argument in arguments:
        if argument in ("--all", "-a"):
            show_defaults = True
        elif argument.startswith("-"):
            writer.line(f"unknown option: {argument}", "red")
            return EXIT_USAGE
        else:
            sections.append(argument.lower())

    known = {view.section for view in container.settings.describe_full()}
    if unknown := sorted(set(sections) - known):
        writer.line(f"no such section: {', '.join(unknown)}", "red")
        writer.line(f"known: {', '.join(sorted(known))}", "dim")
        return EXIT_USAGE

    render_config(container, writer, sections=sections or None, show_defaults=show_defaults)
    return EXIT_OK


def render_config(
    container: Container,
    writer: Writer,
    *,
    sections: list[str] | None,
    show_defaults: bool,
) -> None:
    """Group by section; mark which values came from the environment.

    Defaults are hidden unless asked for. A dump of thirty-eight settings buries the
    four the operator changed, and the four they changed are always the ones that
    matter.
    """
    views = container.settings.describe_full()
    if sections:
        views = tuple(view for view in views if view.section in sections)

    shown = views if show_defaults else tuple(view for view in views if view.origin == "env")

    if not shown:
        writer.line("  every setting is at its default — run with --all to see them.", "dim")
        return

    by_section: dict[str, list[SettingView]] = {}
    for view in shown:
        by_section.setdefault(view.section, []).append(view)

    for section, entries in by_section.items():
        writer.line(f"  [{section}]", "cyan", "bold")
        width = max(len(entry.variable) for entry in entries)
        for entry in entries:
            origin = "" if entry.origin == "env" else writer.paint("  (default)", "dim")
            writer.line(f"    {entry.variable:<{width}}  {entry.value}{origin}")

    hidden = len(views) - len(shown)
    if hidden:
        writer.line(f"  {hidden} more at their defaults — --all to show.", "dim")
