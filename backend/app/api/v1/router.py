"""
API v1 Router - Combines all endpoint routers.
"""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    ask,
    auth,
    categories,
    menu,
    orders,
    admin,
    config,
    inventory,
    cash_counter,
    analytics,
    print_jobs,
    settings,
    costing,
    attendance,
    waste,
    batches,
)

api_router = APIRouter()

# Include all endpoint routers with their prefixes and tags
api_router.include_router(auth.router, prefix="/auth", tags=["authentication"])
api_router.include_router(categories.router, prefix="/categories", tags=["categories"])
api_router.include_router(menu.router, prefix="/menu", tags=["menu"])
api_router.include_router(orders.router, prefix="/orders", tags=["orders"])
api_router.include_router(admin.router, prefix="/admin", tags=["admin"])
api_router.include_router(config.router, prefix="/config", tags=["config"])
api_router.include_router(inventory.router, prefix="/inventory", tags=["inventory"])
api_router.include_router(cash_counter.router, prefix="/cash-counter", tags=["cash-counter"])
api_router.include_router(analytics.router, prefix="/analytics", tags=["analytics"])
api_router.include_router(print_jobs.router, prefix="/print-jobs", tags=["print-relay"])
api_router.include_router(settings.router, prefix="/settings", tags=["settings"])
api_router.include_router(costing.router, prefix="/costing", tags=["costing"])
api_router.include_router(batches.router, prefix="/batches", tags=["batches"])
api_router.include_router(ask.router, prefix="/ask", tags=["ask"])
api_router.include_router(attendance.router, prefix="/staff", tags=["staff"])
api_router.include_router(waste.router, prefix="/waste", tags=["waste"])
