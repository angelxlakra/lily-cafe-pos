"""
Database connection and session management for Lily Cafe POS.
Uses SQLAlchemy with SQLite for local data storage.
"""

from functools import lru_cache

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import Session, sessionmaker, with_loader_criteria
from app.core.config import settings

# Create database engine
connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(settings.DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)

# Create session factory
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Base class for all database models
Base = declarative_base()


def get_db():
    """
    Dependency function to get database session.
    Used in FastAPI route dependencies for automatic session management.

    Usage:
        @app.get("/items")
        def read_items(db: Session = Depends(get_db)):
            return db.query(Item).all()
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Branches. Every table with a `branch` column is filtered to the session's
# branch on read and stamped with it on insert, so no query can forget it.
# The API sets session.info["branch"] (app.api.deps.current_branch); anything
# else (analytics, digest, scripts) reads and writes Lily's rows, as before.
# ---------------------------------------------------------------------------

def branch_of(session) -> str:
    return session.info.get("branch", "lily")


@lru_cache
def _branched_classes(n_mappers: int):
    # Keyed on the mapper count so a model imported later is never left out.
    return tuple(m.class_ for m in Base.registry.mappers if "branch" in m.columns)


@event.listens_for(Session, "do_orm_execute")
def _filter_by_branch(state):
    """Scope ORM SELECTs and ORM bulk UPDATE/DELETE (incl. query.update()/delete()) to the branch.

    Raw text() SQL and Core statements on a Connection don't pass through here and are NOT
    scoped: anything written that way reads or writes every branch.
    """
    if (state.is_select and not state.is_column_load and not state.is_relationship_load) \
            or state.is_update or state.is_delete:
        branch = branch_of(state.session)
        state.statement = state.statement.options(*(
            with_loader_criteria(cls, lambda c: c.branch == branch, include_aliases=True)
            for cls in _branched_classes(len(Base.registry.mappers))
        ))


@event.listens_for(Session, "before_flush")
def _stamp_branch(session, flush_context, instances):
    for obj in session.new:
        if "branch" in obj.__mapper__.columns and obj.branch is None:
            obj.branch = branch_of(session)


# Columns added to `orders` after the table already shipped. Kept here so both
# init_db() and scripts/migrate_add_order_columns.py apply them the same way.
# create_all() only creates missing *tables*, never missing columns.
_ORDER_ADDED_COLUMNS = {
    "canceled_at": "DATETIME",
    "canceled_by": "VARCHAR(50)",
    "cancel_reason": "VARCHAR(255)",
    "last_edited_at": "DATETIME",
    "last_edited_by": "VARCHAR(50)",
    "edit_count": "INTEGER DEFAULT 0 NOT NULL",
    "notes": "VARCHAR(500)",
}


# Columns added to inventory tables after they shipped.
_INVENTORY_ADDED_COLUMNS = {
    "inventory_categories": {"sort_order": "INTEGER DEFAULT 0 NOT NULL"},
    "inventory_items": {
        "sort_order": "INTEGER DEFAULT 0 NOT NULL",
        "count_mode": "VARCHAR(10) DEFAULT 'number' NOT NULL",
        "pack_size": "NUMERIC(10, 3)",
        "pack_unit": "VARCHAR(20)",
        "needs_setup": "BOOLEAN DEFAULT 0 NOT NULL",
        # vendors is created by create_all() before this runs.
        "default_vendor_id": "INTEGER REFERENCES vendors(id)",
        "brand": "VARCHAR(100)",
        "price_amount": "NUMERIC(12, 4)",
        "price_qty": "NUMERIC(12, 4)",
        "price_unit": "VARCHAR(20)",
        "mrp_amount": "NUMERIC(12, 4)",
        "mrp_qty": "NUMERIC(12, 4)",
        "mrp_unit": "VARCHAR(20)",
        "branch": "VARCHAR(20) DEFAULT 'lily' NOT NULL",
        "source_item_id": "INTEGER",
        "daily_qty": "NUMERIC(10, 2)",
        "daily_marys_qty": "NUMERIC(10, 2)",
    },
    "inventory_transactions": {
        "total_amount": "NUMERIC(10, 2)",
        # vendors is created by create_all() before this runs.
        "vendor_id": "INTEGER REFERENCES vendors(id)",
        "pack_count": "NUMERIC(10, 3)",
        "unit": "VARCHAR(20)",
        "price_status": "VARCHAR(10)",
        "price_reviewed_at": "DATETIME",
        # batches is created by create_all() before this runs.
        "batch_id": "INTEGER REFERENCES batches(id)",
        "branch": "VARCHAR(20) DEFAULT 'lily' NOT NULL",
    },
    "vendors": {
        "message_template": "VARCHAR(1000)",
        "on_morning_run": "BOOLEAN DEFAULT 0 NOT NULL",
        "archived_at": "DATETIME",
        "branch": "VARCHAR(20) DEFAULT 'lily' NOT NULL",
    },
    "inventory_counts": {"branch": "VARCHAR(20) DEFAULT 'lily' NOT NULL"},
    "dish_costings": {"branch": "VARCHAR(20) DEFAULT 'lily' NOT NULL"},
}


# Coins, added after the cash counter shipped with notes only.
_CASH_COINS = ("coin_20s", "coin_10s", "5s", "2s", "1s")
_CASH_ADDED_COLUMNS = {
    "daily_cash_counter": {
        **{f"opening_{c}": "INTEGER DEFAULT 0 NOT NULL" for c in _CASH_COINS},
        **{f"closing_{c}": "INTEGER" for c in _CASH_COINS},
    },
}

_STAFF_ADDED_COLUMNS = {
    "staff": {
        "pay_type": "VARCHAR(10) DEFAULT 'monthly' NOT NULL",
        "hours_per_day": "NUMERIC(4, 2) DEFAULT 8 NOT NULL",
    },
    "payslips": {"overtime_pay": "NUMERIC(10, 2) DEFAULT 0 NOT NULL"},
}


def _ensure_columns(bind, table: str, columns: dict[str, str]) -> list[str]:
    """Add any of ``columns`` missing from ``table``. Idempotent."""
    inspector = inspect(bind)
    if table not in inspector.get_table_names():
        return []

    existing = {col["name"] for col in inspector.get_columns(table)}
    added = []

    with bind.connect() as conn:
        for name, ddl_type in columns.items():
            if name in existing:
                continue
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl_type}"))
            added.append(name)
        if added:
            conn.commit()

    return added


def ensure_order_columns(bind=None) -> list[str]:
    """
    Add any missing columns to the orders table.

    Idempotent — safe to call on every startup. Returns the names of the
    columns that were actually added.
    """
    return _ensure_columns(bind or engine, "orders", _ORDER_ADDED_COLUMNS)


def ensure_inventory_columns(bind=None) -> list[str]:
    """Add columns introduced after the inventory tables shipped. Idempotent."""
    bind = bind or engine
    added = []
    for table, columns in _INVENTORY_ADDED_COLUMNS.items():
        added += _ensure_columns(bind, table, columns)
    _backfill_transaction_units(bind)
    return added


def _backfill_transaction_units(bind) -> None:
    """Give rows from before transactions recorded a unit their item's current one.

    That is the unit everything already assumed they were in, so nothing that
    worked before changes; from here on each new row records its own.
    """
    tables = set(inspect(bind).get_table_names())
    if not {"inventory_transactions", "inventory_items"} <= tables:
        return
    with bind.begin() as conn:
        conn.execute(text(
            "UPDATE inventory_transactions SET unit = "
            "(SELECT unit FROM inventory_items WHERE inventory_items.id = inventory_transactions.item_id) "
            "WHERE unit IS NULL"
        ))


def ensure_cash_columns(bind=None) -> list[str]:
    """Add the coin columns to older cash counters. Idempotent."""
    bind = bind or engine
    added = []
    for table, columns in _CASH_ADDED_COLUMNS.items():
        added += _ensure_columns(bind, table, columns)
    return added


def ensure_staff_columns(bind=None) -> list[str]:
    """Add pay_type and hours_per_day to older staff tables. Idempotent."""
    bind = bind or engine
    added = []
    for table, columns in _STAFF_ADDED_COLUMNS.items():
        added += _ensure_columns(bind, table, columns)
    return added


_FK_CHECK = "PRAGMA foreign_key_check(dish_costing_ingredients)"


def ensure_costing_made_items(bind=None) -> bool:
    """Let a costing belong to a kitchen-made inventory item instead of a menu item.

    SQLite can't drop NOT NULL, so an older dish_costings is rebuilt with the
    documented procedure: build the new table beside it, copy, drop the old,
    rename the new. The old table is never renamed, which would make SQLite
    rewrite the foreign key in dish_costing_ingredients. Idempotent; returns
    whether it rebuilt.
    """
    from app.models.costing_models import DishCosting

    bind = bind or engine
    # SQLite only: the PRAGMAs and the rebuild exist because SQLite can't ALTER a column.
    if bind.dialect.name != "sqlite" or "dish_costings" not in inspect(bind).get_table_names():
        return False
    old = {r[1]: r[3] for r in _table_info(bind, "dish_costings")}
    if "inventory_item_id" in old and not old["menu_item_id"]:
        return False

    _rebuild(bind, DishCosting.__table__, _FK_CHECK)
    return True


def _rebuild(bind, table, fk_check: str | None = None) -> None:
    """Rebuild ``table`` from its model with SQLite's documented procedure.

    Builds the new table beside the old, copies the shared columns, drops the
    old and renames the new. The old table is never renamed, which would make
    SQLite rewrite foreign keys that point at it. ``fk_check`` is a PRAGMA
    whose row count must not grow (rows elsewhere that point here).
    """
    from sqlalchemy.schema import CreateTable

    name = table.name
    old = {r[1] for r in _table_info(bind, name)}
    ddl = str(CreateTable(table).compile(dialect=bind.dialect)).replace(
        f"CREATE TABLE {name}", f"CREATE TABLE {name}_new", 1
    )
    shared = ", ".join(c.name for c in table.columns if c.name in old)
    conn = bind.connect()
    fk_before = conn.exec_driver_sql("PRAGMA foreign_keys").scalar()
    broken_before = len(conn.exec_driver_sql(fk_check).fetchall()) if fk_check else 0
    try:
        # A no-op inside a transaction, so it goes first.
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
        # pysqlite only opens a transaction before DML, so the DDL would commit
        # one statement at a time; open it ourselves so a failure undoes it all.
        conn.exec_driver_sql("BEGIN")
        conn.exec_driver_sql(f"DROP TABLE IF EXISTS {name}_new")
        conn.exec_driver_sql(ddl)
        conn.exec_driver_sql(f"INSERT INTO {name}_new ({shared}) SELECT {shared} FROM {name}")
        conn.exec_driver_sql(f"DROP TABLE {name}")
        conn.exec_driver_sql(f"ALTER TABLE {name}_new RENAME TO {name}")
        for index in table.indexes:
            index.create(conn)
        # Foreign keys are off for the copy, so check the rows that point here before keeping it.
        # Only new breakage counts: orphans from before must not stop the app starting.
        broken = len(conn.exec_driver_sql(fk_check).fetchall()) if fk_check else 0
        if broken > broken_before:
            raise RuntimeError(f"{name} rebuild broke {broken - broken_before} foreign-key links")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.exec_driver_sql(f"PRAGMA foreign_keys={'ON' if fk_before else 'OFF'}")
        conn.close()


def ensure_cash_branch(bind=None) -> bool:
    """Give the cash counter a branch: one counter per day per branch, not per day.

    The old UNIQUE(date) can't be dropped in SQLite, so the table is rebuilt;
    every existing counter becomes Lily's. Idempotent; returns whether it rebuilt.
    """
    from app.models.cash_models import DailyCashCounter

    bind = bind or engine
    if bind.dialect.name != "sqlite" or "daily_cash_counter" not in inspect(bind).get_table_names():
        return False
    if "branch" in {r[1] for r in _table_info(bind, "daily_cash_counter")}:
        return False
    _rebuild(bind, DailyCashCounter.__table__)  # nothing points at this table, so no FK check
    return True


def ensure_price_history_guard(bind=None) -> bool:
    """Make dish_price_history append-only: the database itself refuses UPDATE and DELETE.

    SQLite only. Idempotent; returns whether it ran.
    """
    bind = bind or engine
    if bind.dialect.name != "sqlite" or "dish_price_history" not in inspect(bind).get_table_names():
        return False
    with bind.begin() as conn:
        for verb in ("UPDATE", "DELETE"):
            conn.exec_driver_sql(
                f"CREATE TRIGGER IF NOT EXISTS dish_price_history_no_{verb.lower()} "
                f"BEFORE {verb} ON dish_price_history "
                "BEGIN SELECT RAISE(ABORT, 'dish_price_history is append-only'); END"
            )
    return True


def ensure_purchase_edit_guard(bind=None) -> bool:
    """Make purchase_edits (the daily sheet's edit history) append-only, as dish_price_history."""
    bind = bind or engine
    if bind.dialect.name != "sqlite" or "purchase_edits" not in inspect(bind).get_table_names():
        return False
    with bind.begin() as conn:
        for verb in ("UPDATE", "DELETE"):
            conn.exec_driver_sql(
                f"CREATE TRIGGER IF NOT EXISTS purchase_edits_no_{verb.lower()} "
                f"BEFORE {verb} ON purchase_edits "
                "BEGIN SELECT RAISE(ABORT, 'purchase_edits is append-only'); END"
            )
    return True


def _table_info(bind, table: str):
    with bind.connect() as conn:
        return conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()


def init_db():
    """
    Initialize database by creating all tables.
    Should be called on application startup.
    """
    from app.models import models  # noqa
    from app.models.settings_model import AppSetting  # noqa - ensures app_settings table is created
    from app.models.digest_models import DailyDigest  # noqa - ensures daily_digests table is created
    from app.models.costing_models import DishCosting, DishCostingIngredient, DishPriceHistory  # noqa - ensures dish costing tables are created
    from app.models import attendance_models  # noqa - staff, attendance, advances, payslips
    from app.models import waste_models  # noqa - waste log (append-only triggers come with the table)
    from app.models.purchase_edit_models import PurchaseEditLog  # noqa - daily sheet edit history
    from app.models.batch_models import Batch  # noqa - ensures batches table is created
    from app.models import branch_models  # noqa - Mary's daily sales (append-only edits) and transfers

    Base.metadata.create_all(bind=engine)

    # create_all() does not alter existing tables, so bring older databases
    # up to date with the columns added to `orders` since it shipped.
    ensure_order_columns(engine)
    ensure_inventory_columns(engine)
    ensure_costing_made_items(engine)
    ensure_price_history_guard(engine)
    ensure_purchase_edit_guard(engine)
    ensure_cash_columns(engine)
    ensure_cash_branch(engine)
    ensure_staff_columns(engine)
