from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional, Tuple

from sqlalchemy import case, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.orm_models.alert_event import AlertEventDB
from app.orm_models.price_alert import PriceAlertDB
from app.schemas.alerts import AlertStatus, PriceAlertCreate


def _find_duplicate_alert(
    db: Session,
    *,
    user_id: str,
    symbol: str,
    condition: str,
    target_price: Optional[float],
    reference_price: Optional[float],
    lower_bound: Optional[float],
    upper_bound: Optional[float],
    exclude_id: Optional[str] = None,
) -> Optional[PriceAlertDB]:
    query = (
        db.query(PriceAlertDB)
        .filter(
            PriceAlertDB.userID == user_id,
            PriceAlertDB.symbol == symbol,
            PriceAlertDB.condition == condition,
        )
    )
    if exclude_id is not None:
        query = query.filter(PriceAlertDB.id != exclude_id)
    if condition in ("above", "below"):
        query = query.filter(PriceAlertDB.targetPrice == target_price)
    elif condition == "percent_change":
        query = query.filter(
            PriceAlertDB.targetPrice == target_price,
            PriceAlertDB.referencePrice == reference_price,
        )
    elif condition == "range_exit":
        query = query.filter(
            PriceAlertDB.lowerBound == lower_bound,
            PriceAlertDB.upperBound == upper_bound,
        )
    return query.first()


def _duplicate_alert_error(
    symbol: str,
    condition: str,
    target_price: Optional[float],
    lower_bound: Optional[float],
    upper_bound: Optional[float],
) -> ValueError:
    if condition == "range_exit":
        return ValueError(
            f"You already have an alert for {symbol} "
            f"range exit ${lower_bound:.2f}–${upper_bound:.2f}"
        )
    return ValueError(
        f"You already have an alert for {symbol} "
        f"{condition} ${target_price:.2f}"
    )


def create_alert(db: Session, user_id: str, payload: PriceAlertCreate) -> PriceAlertDB:
    condition = payload.condition.value
    existing = _find_duplicate_alert(
        db,
        user_id=user_id,
        symbol=payload.symbol,
        condition=condition,
        target_price=payload.targetPrice,
        reference_price=payload.referencePrice,
        lower_bound=payload.lowerBound,
        upper_bound=payload.upperBound,
    )

    if existing:
        raise _duplicate_alert_error(
            payload.symbol,
            condition,
            payload.targetPrice,
            payload.lowerBound,
            payload.upperBound,
        )

    alert = PriceAlertDB(
        userID=user_id,
        symbol=payload.symbol,
        condition=condition,
        targetPrice=payload.targetPrice,
        referencePrice=payload.referencePrice,
        lowerBound=payload.lowerBound,
        upperBound=payload.upperBound,
        severity=payload.severity.value if payload.severity else "normal",
        expiresAt=payload.expiresAt,
        isActive=True,
    )
    db.add(alert)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        duplicate = _find_duplicate_alert(
            db,
            user_id=user_id,
            symbol=payload.symbol,
            condition=condition,
            target_price=payload.targetPrice,
            reference_price=payload.referencePrice,
            lower_bound=payload.lowerBound,
            upper_bound=payload.upperBound,
        )
        if duplicate:
            raise _duplicate_alert_error(
                payload.symbol,
                condition,
                payload.targetPrice,
                payload.lowerBound,
                payload.upperBound,
            )
        raise
    db.refresh(alert)
    return alert


def list_alerts(
    db: Session,
    user_id: str,
    *,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[PriceAlertDB]:
    query = (
        db.query(PriceAlertDB)
        .filter(PriceAlertDB.userID == user_id)
        .order_by(PriceAlertDB.createdAt.desc())
    )
    if offset:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)
    return query.all()


def get_alert_counts_for_symbols(
    db: Session,
    user_id: str,
    symbols: List[str],
) -> Dict[str, Tuple[int, int, int]]:
    """Return {symbol: (total, active, triggered)} aggregated in one SQL query."""
    if not symbols:
        return {}

    active_expr = case((PriceAlertDB.isActive.is_(True), 1), else_=0)
    triggered_expr = case(
        (
            (PriceAlertDB.isActive.is_(False)) & (PriceAlertDB.triggeredAt.is_not(None)),
            1,
        ),
        else_=0,
    )

    rows = (
        db.query(
            PriceAlertDB.symbol,
            func.count(PriceAlertDB.id),
            func.sum(active_expr),
            func.sum(triggered_expr),
        )
        .filter(
            PriceAlertDB.userID == user_id,
            PriceAlertDB.symbol.in_(symbols),
        )
        .group_by(PriceAlertDB.symbol)
        .all()
    )
    return {
        row[0]: (int(row[1] or 0), int(row[2] or 0), int(row[3] or 0))
        for row in rows
    }


def list_alerts_for_symbols(db: Session, user_id: str, symbols: list[str]) -> List[PriceAlertDB]:
    if not symbols:
        return []

    return (
        db.query(PriceAlertDB)
        .filter(
            PriceAlertDB.userID == user_id,
            PriceAlertDB.symbol.in_(symbols),
        )
        .all()
    )


def list_alerts_by_status(db: Session, user_id: str, status: Optional[AlertStatus]) -> List[PriceAlertDB]:
    query = db.query(PriceAlertDB).filter(PriceAlertDB.userID == user_id)

    if status == AlertStatus.active:
        query = query.filter(PriceAlertDB.isActive.is_(True))
    elif status == AlertStatus.paused:
        query = query.filter(
            PriceAlertDB.isActive.is_(False),
            PriceAlertDB.triggeredAt.is_(None),
        )
    elif status == AlertStatus.triggered:
        query = query.filter(
            PriceAlertDB.isActive.is_(False),
            PriceAlertDB.triggeredAt.is_not(None),
        )

    return query.order_by(PriceAlertDB.createdAt.desc()).all()


def update_alert(
    db: Session,
    user_id: str,
    alert_id: str,
    *,
    is_active: Optional[bool],
    reset_triggered: bool,
    target_price: Optional[float] = None,
    condition: Optional[str] = None,
    severity: Optional[str] = None,
    expires_at: Optional[datetime] = None,
) -> Optional[PriceAlertDB]:
    alert = (
        db.query(PriceAlertDB)
        .filter(
            PriceAlertDB.id == alert_id,
            PriceAlertDB.userID == user_id,
        )
        .first()
    )
    if not alert:
        return None

    if is_active is not None:
        alert.isActive = is_active

    if reset_triggered:
        alert.isActive = True
        alert.triggeredAt = None

    new_target = target_price if target_price is not None else alert.targetPrice
    new_condition = condition if condition is not None else alert.condition

    if target_price is not None or condition is not None:
        duplicate = _find_duplicate_alert(
            db,
            user_id=user_id,
            symbol=alert.symbol,
            condition=new_condition,
            target_price=new_target,
            reference_price=alert.referencePrice,
            lower_bound=alert.lowerBound,
            upper_bound=alert.upperBound,
            exclude_id=alert_id,
        )
        if duplicate:
            raise _duplicate_alert_error(
                alert.symbol,
                new_condition,
                new_target,
                alert.lowerBound,
                alert.upperBound,
            )

        if target_price is not None:
            alert.targetPrice = target_price
        if condition is not None:
            alert.condition = condition

    if severity is not None:
        alert.severity = severity

    if expires_at is not None:
        alert.expiresAt = expires_at

    symbol = alert.symbol
    reference_price = alert.referencePrice
    lower_bound = alert.lowerBound
    upper_bound = alert.upperBound
    alert.updatedAt = datetime.utcnow()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        duplicate = _find_duplicate_alert(
            db,
            user_id=user_id,
            symbol=symbol,
            condition=new_condition,
            target_price=new_target,
            reference_price=reference_price,
            lower_bound=lower_bound,
            upper_bound=upper_bound,
            exclude_id=alert_id,
        )
        if duplicate:
            raise _duplicate_alert_error(
                symbol,
                new_condition,
                new_target,
                lower_bound,
                upper_bound,
            )
        raise
    db.refresh(alert)
    return alert


def delete_alert(db: Session, user_id: str, alert_id: str) -> bool:
    alert = (
        db.query(PriceAlertDB)
        .filter(
            PriceAlertDB.id == alert_id,
            PriceAlertDB.userID == user_id,
        )
        .first()
    )
    if not alert:
        return False

    db.delete(alert)
    db.commit()
    return True


def evaluate_alerts_for_quote(
    db: Session,
    user_id: str,
    symbol: str,
    price: float,
) -> List[PriceAlertDB]:
    now = datetime.utcnow()
    alerts = (
        db.query(PriceAlertDB)
        .filter(
            PriceAlertDB.userID == user_id,
            PriceAlertDB.symbol == symbol,
            PriceAlertDB.isActive.is_(True),
        )
        .all()
    )

    triggered: List[PriceAlertDB] = []
    for alert in alerts:
        alert.lastEvaluatedAt = now

        # Feature 6: Check expiration before evaluating
        if alert.expiresAt and alert.expiresAt < now:
            alert.isActive = False
            continue

        fired = False

        if alert.condition == "above" and alert.targetPrice is not None:
            fired = price >= alert.targetPrice
        elif alert.condition == "below" and alert.targetPrice is not None:
            fired = price <= alert.targetPrice
        elif alert.condition == "percent_change" and alert.referencePrice and alert.targetPrice:
            pct = abs((price - alert.referencePrice) / alert.referencePrice) * 100
            fired = pct >= alert.targetPrice
        elif alert.condition == "range_exit" and alert.lowerBound is not None and alert.upperBound is not None:
            fired = price < alert.lowerBound or price > alert.upperBound

        if fired:
            alert.isActive = False
            alert.triggeredAt = now
            triggered.append(alert)

            # Feature 8: Log trigger event
            event = AlertEventDB(
                alertID=alert.id,
                userID=user_id,
                symbol=symbol,
                condition=alert.condition,
                targetPrice=alert.targetPrice,
                triggerPrice=price,
                triggeredAt=now,
            )
            db.add(event)

    if alerts:
        db.commit()

    return triggered


# --- Feature 8: Alert history ---

def get_alert_history(
    db: Session,
    user_id: str,
    alert_id: str,
) -> List[AlertEventDB]:
    return (
        db.query(AlertEventDB)
        .filter(
            AlertEventDB.alertID == alert_id,
            AlertEventDB.userID == user_id,
        )
        .order_by(AlertEventDB.triggeredAt.desc())
        .all()
    )


def get_recent_alert_events(
    db: Session,
    user_id: str,
    *,
    limit: int = 50,
) -> List[AlertEventDB]:
    return (
        db.query(AlertEventDB)
        .filter(AlertEventDB.userID == user_id)
        .order_by(AlertEventDB.triggeredAt.desc())
        .limit(limit)
        .all()
    )


# --- Feature 10: Bulk management ---

def bulk_update_alerts(
    db: Session,
    user_id: str,
    alert_ids: List[str],
    action: str,
) -> int:
    """Perform a bulk action on alerts. Returns the number of alerts affected."""
    alerts = (
        db.query(PriceAlertDB)
        .filter(
            PriceAlertDB.id.in_(alert_ids),
            PriceAlertDB.userID == user_id,
        )
        .all()
    )

    now = datetime.utcnow()
    count = 0

    for alert in alerts:
        if action == "delete":
            db.delete(alert)
            count += 1
        elif action == "pause":
            if alert.isActive:
                alert.isActive = False
                alert.updatedAt = now
                count += 1
        elif action == "resume":
            if not alert.isActive and alert.triggeredAt is None:
                alert.isActive = True
                alert.updatedAt = now
                count += 1
        elif action == "reset":
            if not alert.isActive and alert.triggeredAt is not None:
                alert.isActive = True
                alert.triggeredAt = None
                alert.updatedAt = now
                count += 1

    if count:
        db.commit()

    return count
