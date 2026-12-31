"""Aggregate router for API v1 endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.agents import router as agents_router
from app.api.v1.auth import router as auth_router
from app.api.v1.brands import router as brands_router
from app.api.v1.campaigns import router as campaigns_router
from app.api.v1.creators import profiles_router, router as creators_router
from app.api.v1.health import router as health_router
from app.api.v1.ml import router as ml_router
from app.api.v1.optimization import router as optimization_router
from app.api.v1.participations import (
    participation_items_router,
    participations_router,
    results_router,
)
from app.api.v1.ready import router as ready_router
from app.api.v1.snapshots import snapshot_items_router, snapshots_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(ready_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(brands_router)
api_v1_router.include_router(creators_router)
api_v1_router.include_router(profiles_router)
api_v1_router.include_router(snapshots_router)
api_v1_router.include_router(snapshot_items_router)
api_v1_router.include_router(campaigns_router)
api_v1_router.include_router(participations_router)
api_v1_router.include_router(participation_items_router)
api_v1_router.include_router(results_router)
api_v1_router.include_router(ml_router)
api_v1_router.include_router(optimization_router)
api_v1_router.include_router(agents_router)
