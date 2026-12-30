from __future__ import annotations

from anyio import CapacityLimiter, WouldBlock
from fastapi import APIRouter, Depends

from app.core.auth_dependencies import get_optional_current_user
from app.core.errors import PublicHTTPException, market_error, public_message
from app.forecasting.worker import ForecastWorkerUnavailable
from app.integrations.alpaca.client import AlpacaMarketDataError
from app.schemas.forecasts import PredictionRequest, PredictionResponse

router = APIRouter(prefix="/predict", tags=["Prediction"])
_forecast_capacity = CapacityLimiter(1)


@router.post("/forecast", response_model=PredictionResponse, dependencies=[Depends(get_optional_current_user)])
async def forecast_prices(
    payload: PredictionRequest,
):
    # Import the ML stack lazily so normal web traffic does not load pandas,
    # sklearn, or serialized models into the 512 MB Render web process.
    from app.forecasting.inference import PredictionModelError, predict_forecast

    try:
        _forecast_capacity.acquire_nowait()
    except WouldBlock:
        raise PublicHTTPException(
            status_code=429,
            detail="The forecast service is busy. Please try again shortly.",
            headers={"Retry-After": "2"},
        )

    try:
        return await predict_forecast(payload)
    except ForecastWorkerUnavailable as exc:
        detail = public_message(exc, {"The forecast worker is busy."},
                                "The forecast worker is unavailable. Please try again.")
        raise PublicHTTPException(status_code=503, detail=detail) from exc
    except AlpacaMarketDataError as exc:
        status_code, detail = market_error(exc)
        raise PublicHTTPException(status_code=status_code, detail=detail)
    except PredictionModelError as exc:
        message = str(exc)
        if "No trained forecasting model" in message:
            raise PublicHTTPException(status_code=503, detail="No trained forecasting model is available.")
        if "artifacts are missing" in message:
            raise PublicHTTPException(status_code=503, detail="Requested forecasting model artifacts are missing.")
        detail = public_message(exc, {
            "Stored model metadata is missing feature columns.",
            "Stored forecasting model bundle is missing the primary model.",
            "No historical data could be fetched for the training universe.",
            "Unable to load historical market data. Please try again.",
        }, "Unable to calculate the forecast. Check the symbol and try again.")
        raise PublicHTTPException(status_code=400, detail=detail)
    except ValueError as exc:
        detail = public_message(exc, {"Not enough historical data to generate prediction features."},
                                "Unable to calculate the forecast. Check your inputs and try again.")
        raise PublicHTTPException(status_code=400, detail=detail)
    finally:
        _forecast_capacity.release()
