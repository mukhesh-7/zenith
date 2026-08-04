"""Composition root.

The only package that instantiates concrete adapters. Everything else receives
dependencies through constructor injection, typed as protocol ports.
"""

from zenith.bootstrap.container import Container, build_container
from zenith.bootstrap.lifecycle import Lifecycle
from zenith.bootstrap.roles import Role, WorkerKind

__all__ = ["Container", "Lifecycle", "Role", "WorkerKind", "build_container"]
