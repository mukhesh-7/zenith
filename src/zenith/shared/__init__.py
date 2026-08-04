"""Cross-cutting kernel: things every layer may depend on and that depend on nothing.

`shared` may not import `modules`, `platform`, `interfaces`, or `bootstrap` (contract R8).
`shared.kernel` is stricter still — it is visible to the domain layer, so it may not
import a third-party library at all.
"""
