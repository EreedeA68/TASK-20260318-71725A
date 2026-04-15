import uuid

from sqlalchemy import ForeignKey, Index
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import BaseModel


class ProcessTransition(BaseModel):
    __tablename__ = "process_transitions"

    from_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("process_nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    to_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("process_nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    condition_expression: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Relationships
    from_node: Mapped["ProcessNode"] = relationship(
        "ProcessNode",
        foreign_keys=[from_node_id],
        back_populates="outgoing_transitions",
    )
    to_node: Mapped["ProcessNode"] = relationship(
        "ProcessNode",
        foreign_keys=[to_node_id],
        back_populates="incoming_transitions",
    )

    __table_args__ = (
        Index("ix_process_transitions_from", "from_node_id"),
        Index("ix_process_transitions_to", "to_node_id"),
    )
