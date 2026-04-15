import uuid

from sqlalchemy import ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import BaseModel


class ProcessNode(BaseModel):
    __tablename__ = "process_nodes"

    process_definition_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("process_definitions.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    ordering: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    config: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Relationships
    process_definition: Mapped["ProcessDefinition"] = relationship(
        "ProcessDefinition", back_populates="nodes"
    )
    outgoing_transitions: Mapped[list["ProcessTransition"]] = relationship(
        "ProcessTransition",
        foreign_keys="ProcessTransition.from_node_id",
        back_populates="from_node",
        lazy="selectin",
        cascade="all, delete-orphan",
    )
    incoming_transitions: Mapped[list["ProcessTransition"]] = relationship(
        "ProcessTransition",
        foreign_keys="ProcessTransition.to_node_id",
        back_populates="to_node",
        lazy="selectin",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_process_nodes_definition_id", "process_definition_id"),
        Index("ix_process_nodes_type", "type"),
    )
