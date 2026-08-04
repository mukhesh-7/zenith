"""Prometheus exposition, scraped on the internal network."""

from __future__ import annotations

from fastapi import APIRouter, Response

from zenith.shared.observability.metrics import render

router = APIRouter(tags=["observability"])


@router.get("/metrics", include_in_schema=False, summary="Prometheus metrics")
async def metrics() -> Response:
    payload, content_type = render()
    return Response(content=payload, media_type=content_type)
