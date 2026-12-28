"""Database tables. SQLite locally, Postgres in production (DATABASE_URL).

Seven tables:
  shipments      one row per NDR'd shipment, as read from the TMS
  conversations  one chat per NDR, with the engine's state as JSON
  messages       every message in and out (bot, customer, desk agent)
  events         the per-shipment timeline shown in the console
  writebacks     the outbox of TMS writes, with idempotency keys
  opt_outs       customers who said STOP (by phone hash), kept even if the TMS is down
  llm_calls      tokens and rupee cost of every LLM call
"""
import os
from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text,
                        create_engine, event)
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./ndr.db")
if DATABASE_URL.startswith("postgres://"):           # Render/Neon style URLs
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

_kw = {"connect_args": {"check_same_thread": False, "timeout": 30}} if DATABASE_URL.startswith("sqlite") else {"pool_pre_ping": True}
engine = create_engine(DATABASE_URL, **_kw)
if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _wal(conn, _):
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")   # parallel hook calls wait their turn, never "database is locked"

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
Base = declarative_base()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Shipment(Base):
    __tablename__ = "shipments"
    awb = Column(String, primary_key=True)
    ndr_id = Column(String, index=True)
    brand = Column(String, index=True)
    reason_code = Column(String, index=True)
    courier_remark = Column(String)
    attempt_no = Column(Integer)
    attempted_at = Column(DateTime(timezone=True))
    cod_amount = Column(Integer)
    customer_name = Column(String)
    customer_phone = Column(String)        # never sent to the LLM; masked in the console
    preferred_language = Column(String)
    address = Column(JSON)
    items = Column(JSON)
    raw = Column(JSON)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Conversation(Base):
    __tablename__ = "conversations"
    id = Column(String, primary_key=True)
    awb = Column(String, ForeignKey("shipments.awb"), index=True)
    ndr_id = Column(String, index=True)
    brand = Column(String, index=True)
    reason_code = Column(String, index=True)
    channel = Column(String, default="web")          # web | eval
    token = Column(String, unique=True, index=True)  # customer chat link
    status = Column(String, index=True)
    lang = Column(String, index=True)
    outcome = Column(String, index=True)
    state = Column(JSON)
    taken_over_by = Column(String)                   # desk user who owns the chat
    tms_key = Column(String)                         # per-conversation key (eval hook); else global
    needs_attention = Column(Boolean, default=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)
    first_contact_at = Column(DateTime(timezone=True))
    last_bot_at = Column(DateTime(timezone=True))
    last_customer_at = Column(DateTime(timezone=True))
    resolved_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(String, ForeignKey("conversations.id"), index=True)
    sender = Column(String)                          # bot | customer | agent | system
    text = Column(Text)
    author = Column(String)                          # desk user for agent messages
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Event(Base):
    __tablename__ = "events"
    id = Column(Integer, primary_key=True, autoincrement=True)
    awb = Column(String, index=True)
    conversation_id = Column(String, index=True)
    kind = Column(String)
    detail = Column(JSON)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class WriteBack(Base):
    __tablename__ = "writebacks"
    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(String, index=True)
    awb = Column(String, index=True)
    action = Column(String)
    payload = Column(JSON)
    idempotency_key = Column(String, unique=True)
    status = Column(String, index=True)              # pending | ok | rejected | failed
    attempts = Column(Integer, default=0)
    last_error = Column(String)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class OptOut(Base):
    __tablename__ = "opt_outs"
    phone_hash = Column(String, primary_key=True)
    awb = Column(String)
    synced = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Setting(Base):
    """Small key/value store, e.g. the poller's own sandbox key."""
    __tablename__ = "settings"
    key = Column(String, primary_key=True)
    value = Column(String)


class LLMCall(Base):
    __tablename__ = "llm_calls"
    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(String, index=True)
    provider = Column(String)
    model = Column(String)
    prompt_tokens = Column(Integer)
    completion_tokens = Column(Integer)
    cost_inr = Column(Float)
    created_at = Column(DateTime(timezone=True), default=utcnow)


def init_db() -> None:
    Base.metadata.create_all(engine)
