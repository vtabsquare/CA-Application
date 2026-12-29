"""Database session, column types and the automatic tenant filter."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import BigInteger, DateTime, ForeignKey, Uuid, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker, with_loader_criteria
from sqlalchemy.types import TypeDecorator

from .config import settings

CENT = Decimal("0.01")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id() -> str:
    return str(uuid.uuid4())


def money(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(CENT, ROUND_HALF_UP)


class Money(TypeDecorator):
    """Rupees as Decimal in Python, whole paise in the database. No floats anywhere."""

    impl = BigInteger
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else int(money(value) * 100)

    def process_result_value(self, value, dialect):
        return None if value is None else (Decimal(int(value)) / 100).quantize(CENT)


class Base(DeclarativeBase):
    pass


class Row:
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Owned(Row):
    """Every record that belongs to a firm."""

    tenant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("tenants.id"), index=True)
    created_by: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


is_sqlite = settings.database_url.startswith("sqlite")
engine = create_engine(
    settings.database_url,
    pool_pre_ping=is_sqlite,
    pool_size=10 if not is_sqlite else 5,
    max_overflow=20 if not is_sqlite else 10,
    pool_recycle=300,
    connect_args={"check_same_thread": False, "timeout": 30} if is_sqlite else {},
)
if is_sqlite:

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")


SessionLocal = sessionmaker(engine, expire_on_commit=False)


@event.listens_for(Session, "do_orm_execute")
def _tenant_filter(state):
    """Second line of defence: once a session is bound to a firm, every ORM read,
    update and delete on firm-owned tables is limited to that firm."""
    tid = state.session.info.get("tenant_id")
    if tid and not state.is_column_load and not state.is_relationship_load:
        state.statement = state.statement.options(
            with_loader_criteria(Owned, lambda cls: cls.tenant_id == tid, include_aliases=True, track_closure_variables=True)
        )


@event.listens_for(Session, "before_flush")
def _tenant_stamp(session, *_):
    tid = session.info.get("tenant_id")
    if not tid:
        return
    for obj in session.new | session.dirty | session.deleted:
        if isinstance(obj, Owned):
            if obj.tenant_id is None and obj in session.new:
                obj.tenant_id = tid
                obj.created_by = obj.created_by or session.info.get("user_id")
            elif obj.tenant_id != tid:
                raise PermissionError("Cross-tenant write blocked")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
