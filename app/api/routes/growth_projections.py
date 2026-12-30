from __future__ import annotations

from typing import Optional

from anyio import CapacityLimiter, WouldBlock
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth_dependencies import get_optional_current_user
from app.core.db_dependencies import get_db
from app.core.errors import PublicHTTPException, market_error, public_message
from app.integrations.alpaca.client import AlpacaMarketDataError
from app.orm_models.user import UserDB
from app.schemas.growth_projections import (
    LongTermProjectionRequest,
    LongTermProjectionResponse,
)
from app.services.simulation_history import save_growth_projection_history

PROJECTION_FALLBACK = "Unable to calculate the projection. Check your inputs and try again."
PROJECTION_ERRORS = {
    "Projection dependencies are not installed. Install requirements.txt to use long-term projections.",
    "symbol is required.",
    "years must be between 1 and 50.",
    "initialAmount must be greater than 0.",
    "recurringContribution cannot be negative.",
    "expectedAnnualReturn must be greater than -0.95.",
    "annualVolatility cannot be negative.",
    "inflationRate cannot be negative.",
    "simulationRuns must be greater than 0.",
    "simulationRuns cannot exceed 10000.",
    "At least 3 years of monthly history is required to derive projection defaults.",
    "No historical data is available for that symbol.",
    "Unable to generate the requested monthly projection range.",
}

router = APIRouter(prefix="/project", tags=["Projection"])
_projection_capacity = CapacityLimiter(1)


@router.post("/long-term", response_model=LongTermProjectionResponse)
async def project_long_term_growth(
    payload: LongTermProjectionRequest,
    db: Session = Depends(get_db),
    user: Optional[UserDB] = Depends(get_optional_current_user),
):
    from app.projections.engine import LongTermProjectionError, project_long_term

    try:
        _projection_capacity.acquire_nowait()
    except WouldBlock:
        raise PublicHTTPException(
            status_code=429,
            detail="The projection service is busy. Please try again shortly.",
            headers={"Retry-After": "2"},
        )

    try:
        result = await project_long_term(payload)
        if user is not None:
            save_growth_projection_history(db, user.userID, payload, result)
        return result
    except AlpacaMarketDataError as exc:
        status_code, detail = market_error(exc)
        raise PublicHTTPException(status_code=status_code, detail=detail)
    except LongTermProjectionError as exc:
        detail = public_message(exc, PROJECTION_ERRORS, PROJECTION_FALLBACK)
        raise PublicHTTPException(status_code=400, detail=detail)
    except ValueError:
        raise PublicHTTPException(status_code=400, detail=PROJECTION_FALLBACK)
    finally:
        _projection_capacity.release()
