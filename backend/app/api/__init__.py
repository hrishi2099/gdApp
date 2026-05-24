from fastapi import APIRouter

from app.api import auth, change_events, health, plots, users

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
api_router.include_router(plots.router, prefix="/plots", tags=["plots"])
api_router.include_router(change_events.router, prefix="/change-events", tags=["change-events"])
