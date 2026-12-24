from alembic import context

from app import models  # noqa: F401
from app.db import Base, Money, engine


def render(type_, obj, autogen):
    if type_ == "type" and isinstance(obj, Money):
        return "sa.BigInteger()"
    return False


with engine.connect() as conn:
    context.configure(connection=conn, target_metadata=Base.metadata, render_item=render, render_as_batch=conn.dialect.name == "sqlite")
    with context.begin_transaction():
        context.run_migrations()
