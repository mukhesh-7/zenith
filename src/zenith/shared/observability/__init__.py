"""Logging, metrics, and tracing.

Instrumentation is configured once, at boot, by the composition root. Nothing here
runs at import time — importing a module must never open a socket or read config.
"""
