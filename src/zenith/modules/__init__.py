"""The eight bounded contexts.

Every module has the same shape:

    <context>/
    ├── api.py            the only import surface for other modules
    ├── domain/           imports nothing outside stdlib and shared.kernel
    ├── application/      use cases, depending on its own domain and ports
    └── infrastructure/   implements this module's ports

Modules communicate through domain events, never by reaching into each other.
"""
