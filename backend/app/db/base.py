"""
Import all models here to ensure they are registered with SQLAlchemy Base.
This allows Alembic migrations to detect all models.
"""

from app.db.session import Base  # noqa
from app.models.models import (  # noqa
    Category,
    MenuItem,
    Order,
    OrderItem,
    OrderItemChange,
    OrderAuditEvent,
    Payment,
    OrderStatus,
    PaymentMethod,
)
from app.models.inventory_models import (  # noqa
    InventoryCategory,
    InventoryItem,
    InventoryTransaction,
    TransactionType,
    Vendor,
)
from app.models.cash_models import DailyCashCounter  # noqa
from app.models.settings_model import AppSetting  # noqa
from app.models.oauth_models import (  # noqa
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthGrantToken,
    OAuthPendingAuthorization,
)

from app.models.costing_models import ( DishCosting, DishCostingIngredient)
from app.models.purchase_edit_models import PurchaseEditLog  # noqa
from app.models.batch_models import Batch  # noqa

__all__ = [
    "Base",
    "Category",
    "MenuItem",
    "Order",
    "OrderItem",
    "OrderItemChange",
    "OrderAuditEvent",
    "Payment",
    "OrderStatus",
    "PaymentMethod",
    "InventoryCategory",
    "InventoryItem",
    "InventoryTransaction",
    "TransactionType",
    "Vendor",
    "DailyCashCounter",
    "AppSetting",
    "DishCosting", # Dish Costing
    "DishCostingIngredient", # Dish Costing
    "OAuthClient",
    "OAuthPendingAuthorization",
    "OAuthAuthorizationCode",
    "OAuthGrantToken",
]
from app.models.attendance_models import (  # noqa
    Attendance, AttendanceSettings, Payslip, Staff, StaffAdvance,
)
from app.models.waste_models import WasteEntry  # noqa
from app.models.branch_models import DailySales, DailySalesEdit, StockTransfer  # noqa
from app.models.market_run_models import MarketRun, MarketRunLine  # noqa
from app.models.recipe_chat_models import RecipeChatSession  # noqa
