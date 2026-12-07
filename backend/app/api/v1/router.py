"""
API v1 Router - Combines all endpoint routers.
"""

from fastapi import APIRouter, Depends

from app.api.deps import current_branch, lily_only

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
    marys,
)

api_router = APIRouter()
# Routers whose data belongs to one branch (Lily Cafe or Mary's Kitchen).
_BRANCHED = [Depends(current_branch)]
_LILY = [Depends(lily_only)]

# Include all endpoint routers with their prefixes and tags
api_router.include_router(auth.router, prefix="/auth", tags=["authentication"])
api_router.include_router(categories.router, prefix="/categories", tags=["categories"])
api_router.include_router(menu.router, prefix="/menu", tags=["menu"], dependencies=_LILY)
api_router.include_router(orders.router, prefix="/orders", tags=["orders"], dependencies=_LILY)
api_router.include_router(admin.router, prefix="/admin", tags=["admin"], dependencies=_LILY)
api_router.include_router(config.router, prefix="/config", tags=["config"])
api_router.include_router(inventory.router, prefix="/inventory", tags=["inventory"], dependencies=_BRANCHED)
api_router.include_router(cash_counter.router, prefix="/cash-counter", tags=["cash-counter"], dependencies=_BRANCHED)
api_router.include_router(analytics.router, prefix="/analytics", tags=["analytics"], dependencies=_LILY)
api_router.include_router(print_jobs.router, prefix="/print-jobs", tags=["print-relay"])
api_router.include_router(settings.router, prefix="/settings", tags=["settings"])
api_router.include_router(costing.router, prefix="/costing", tags=["costing"], dependencies=_BRANCHED)
api_router.include_router(batches.router, prefix="/batches", tags=["batches"], dependencies=_BRANCHED)
api_router.include_router(ask.router, prefix="/ask", tags=["ask"])
api_router.include_router(attendance.router, prefix="/staff", tags=["staff"], dependencies=_BRANCHED)
api_router.include_router(waste.router, prefix="/waste", tags=["waste"], dependencies=_BRANCHED)
api_router.include_router(marys.router, prefix="/marys", tags=["marys-kitchen"], dependencies=_BRANCHED)
