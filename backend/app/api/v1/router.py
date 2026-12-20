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
    market_runs,
    recipe_chat,
)

api_router = APIRouter()

# Every router names its branch scope; there is no default, so a new router
# can't silently hand Lily's rows to a Mary's Kitchen login.
#   branched: data belongs to one branch, every query filtered by the request's branch.
#   lily:     Lily Cafe only (orders, menu, billing, settings...): a Mary's login gets 403.
#   shared:   the same for both branches (login, item categories).
_SCOPES = {
    "branched": [Depends(current_branch)],
    "lily": [Depends(lily_only)],
    "shared": [],
}
_ROUTERS = [
    (auth, "/auth", "authentication", "shared"),
    (categories, "/categories", "categories", "shared"),
    (menu, "/menu", "menu", "lily"),
    (orders, "/orders", "orders", "lily"),
    (admin, "/admin", "admin", "lily"),
    (config, "/config", "config", "lily"),
    (inventory, "/inventory", "inventory", "branched"),
    (cash_counter, "/cash-counter", "cash-counter", "branched"),
    (analytics, "/analytics", "analytics", "lily"),
    (print_jobs, "/print-jobs", "print-relay", "lily"),
    (settings, "/settings", "settings", "lily"),
    (costing, "/costing", "costing", "branched"),
    (batches, "/batches", "batches", "branched"),
    (ask, "/ask", "ask", "lily"),
    (recipe_chat, "/recipe-chat", "recipe-chat", "branched"),
    (attendance, "/staff", "staff", "branched"),
    (waste, "/waste", "waste", "branched"),
    (marys, "/marys", "marys-kitchen", "branched"),
    (market_runs, "/market-runs", "market-runs", "branched"),
]
for module, prefix, tag, scope in _ROUTERS:
    api_router.include_router(module.router, prefix=prefix, tags=[tag], dependencies=_SCOPES[scope])
