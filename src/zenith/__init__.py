"""Zenith — AI model intelligence platform.

Four rings, outermost first: interfaces, modules, platform, shared. Dependencies point
inward. `bootstrap` sits outside them as the composition root and is the only place
concrete adapters are instantiated.
"""

__all__ = ["__version__"]

__version__ = "0.3.0"
