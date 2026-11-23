from datetime import datetime
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    text,
)
from app.core.database import Base


class PriceAlertDB(Base):
    __tablename__ = "price_alerts"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    userID = Column(
        String,
        ForeignKey(
            "users.userID",
            name="fk_price_alerts_user_id_users",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )

    symbol = Column(String, nullable=False, index=True)
    condition = Column(String, nullable=False)
    targetPrice = Column(Float, nullable=True)

    # Fields for percent_change condition
    referencePrice = Column(Float, nullable=True)

    # Fields for range_exit condition
    lowerBound = Column(Float, nullable=True)
    upperBound = Column(Float, nullable=True)

    severity = Column(String, nullable=True, default="normal")
    expiresAt = Column(DateTime, nullable=True)

    isActive = Column(Boolean, default=True, nullable=False)
    createdAt = Column(DateTime, default=datetime.utcnow, nullable=False)
    updatedAt = Column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )
    lastEvaluatedAt = Column(DateTime, nullable=True)
    triggeredAt = Column(DateTime, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "condition IN ('above', 'below', 'percent_change', 'range_exit')",
            name="ck_price_alert_condition",
        ),
        Index(
            "idx_price_alert_user_symbol_active",
            "userID",
            "symbol",
            "isActive",
        ),
        Index(
            "uq_price_alert_above_below",
            "userID",
            "symbol",
            "condition",
            "targetPrice",
            unique=True,
            sqlite_where=text("condition IN ('above', 'below')"),
            postgresql_where=text("condition IN ('above', 'below')"),
        ),
        Index(
            "uq_price_alert_percent_change",
            "userID",
            "symbol",
            "condition",
            "targetPrice",
            "referencePrice",
            unique=True,
            sqlite_where=text("condition = 'percent_change'"),
            postgresql_where=text("condition = 'percent_change'"),
        ),
        Index(
            "uq_price_alert_range_exit",
            "userID",
            "symbol",
            "condition",
            "lowerBound",
            "upperBound",
            unique=True,
            sqlite_where=text("condition = 'range_exit'"),
            postgresql_where=text("condition = 'range_exit'"),
        ),
    )
