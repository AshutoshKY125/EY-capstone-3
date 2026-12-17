from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from common.db import TZ, Base


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    # Event id plus template, so that a repeated event never creates a second message.
    dedupe_key: Mapped[str] = mapped_column(String(120), unique=True)
    recipient_type: Mapped[str] = mapped_column(String(10))
    recipient_id: Mapped[str] = mapped_column(String(40), index=True)
    channel: Mapped[str] = mapped_column(String(10))
    template: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict] = mapped_column(JSON)
    subject_ref: Mapped[str | None] = mapped_column(String(40), index=True)
    due_at: Mapped[datetime] = mapped_column(TZ, index=True)
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    destination: Mapped[str | None] = mapped_column(String(60))  # masked
    created_at: Mapped[datetime] = mapped_column(TZ)
    sent_at: Mapped[datetime | None] = mapped_column(TZ)


class ProviderMessage(Base):
    """What the mock SMS and email provider accepted. One row per notification at most."""
    __tablename__ = "mock_provider_messages"
    notification_id: Mapped[str] = mapped_column(ForeignKey("notifications.id"), primary_key=True)
    accepted_at: Mapped[datetime] = mapped_column(TZ)
