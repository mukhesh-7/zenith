"""Fakes, not mocks.

A fake is an in-memory implementation that preserves the port's behaviour; a mock
asserts that a particular call was made. Tests written against mocks assert the
implementation and break on every refactor. Tests written against fakes assert the
contract and survive one.

Fakes are shared test infrastructure and are themselves tested (10-testing §3).
"""
