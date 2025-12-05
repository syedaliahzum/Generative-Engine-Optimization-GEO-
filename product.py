"""
Product and competitor models for MetricAI.

Products are the brands/companies being tracked for AI visibility.
"""

from datetime import datetime
from typing import List, Optional

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, JSON
from sqlalchemy.orm import relationship, Mapped, mapped_column

from api.database import Base


class Product(Base):
    """Product (brand/company) being tracked."""

    __tablename__ = "products"

    # Primary key
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)

    # Foreign keys
    organization_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # Product information
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    logo_url: Mapped[Optional[str]] = mapped_column(String(500))

    # Classification
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    industry: Mapped[Optional[str]] = mapped_column(String(100))
    category: Mapped[Optional[str]] = mapped_column(String(100))
    tags: Mapped[Optional[str]] = mapped_column(String(500))

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    # Anonymous support
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )  # For temporary anonymous products (TTL)
    ip_address: Mapped[Optional[str]] = mapped_column(String(50))  # For rate limiting anonymous users

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization", back_populates="products")
    competitors: Mapped[List["Competitor"]] = relationship(
        "Competitor", back_populates="product", cascade="all, delete-orphan"
    )
    prompts: Mapped[List["Prompt"]] = relationship(
        "Prompt", back_populates="product", cascade="all, delete-orphan"
    )
    visibility_metrics: Mapped[List["VisibilityMetrics"]] = relationship(
        "VisibilityMetrics", back_populates="product", cascade="all, delete-orphan"
    )
    readiness_results: Mapped[List["AIReadinessResult"]] = relationship(
        "AIReadinessResult", back_populates="product", cascade="all, delete-orphan"
    )
    recommendations: Mapped[List["Recommendation"]] = relationship(
        "Recommendation", back_populates="product", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Product {self.name}>"

    @property
    def is_anonymous(self) -> bool:
        """Check if this is an anonymous (temporary) product."""
        return self.organization.name == "Anonymous System" if self.organization else False


class Competitor(Base):
    """Competitor brands to track alongside the main product."""

    __tablename__ = "competitors"

    # Primary key
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)

    # Foreign key
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # Competitor information
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    logo_url: Mapped[Optional[str]] = mapped_column(String(500))

    # Tracking configuration
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    track_level: Mapped[str] = mapped_column(String(50), default="basic", nullable=False)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    product: Mapped["Product"] = relationship("Product", back_populates="competitors")
    mentions: Mapped[List["BrandMention"]] = relationship(
        "BrandMention", back_populates="competitor", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Competitor {self.name} for Product {self.product_id}>"