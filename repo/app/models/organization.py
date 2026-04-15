from sqlalchemy import Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import BaseModel


class Organization(BaseModel):
    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    user_organizations: Mapped[list["UserOrganization"]] = relationship(
        "UserOrganization", back_populates="organization", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_organizations_code", "code"),
        Index("ix_organizations_created_at", "created_at"),
    )
