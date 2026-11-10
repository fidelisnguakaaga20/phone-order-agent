from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class ConversationSession(Base):
    """
    One ongoing conversation per phone number (shared by voice and WhatsApp).

    Every incoming message locks this row while it is processed, so messages from the
    same customer are handled one at a time, while different customers run in parallel
    and never see each other's orders.
    """
    __tablename__ = "conversation_sessions"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    phone_number: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), nullable=True)
    # ORDERING -> AWAITING_CONFIRMATION -> (CONFIRMED | CANCELLED) -> next conversation
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="ORDERING")
    last_channel: Mapped[str] = mapped_column(String(16), nullable=False, default="whatsapp")
    # Chat history (LangChain messages as JSON), trimmed to the most recent turns
    messages_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    updated_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
