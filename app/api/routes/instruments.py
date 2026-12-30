from __future__ import annotations

from fastapi import APIRouter, Query
from app.core.errors import PublicHTTPException, market_error, public_message
from app.integrations.alpaca.client import AlpacaMarketDataError
from app.schemas.instruments import (
    InstrumentDetailResponse,
    InstrumentRange,
    SimilarInstrumentsResponse,
)
from app.services.instruments import get_instrument_detail, get_similar_instruments

INSTRUMENT_FALLBACK = "Unable to load this instrument. Check the symbol and try again."
INSTRUMENT_ERRORS = {
    "That instrument is not available in the supported catalog.",
    "That instrument is not currently available for similar instruments.",
    "That instrument is not currently available for chart loading.",
    "No historical price data is available for that instrument.",
    "Not enough historical price data is available for the selected range.",
    "Not enough historical price data is available for that instrument.",
    "Instrument is not active and tradable.",
    "Not enough historical prices are available yet.",
    "Historical prices do not contain a usable price range.",
}

router = APIRouter(prefix="/instruments", tags=["instruments"])


@router.get("/similar/{symbol:path}", response_model=SimilarInstrumentsResponse)
async def similar_instruments(
    symbol: str,
    limit: int = Query(default=8, ge=1, le=12),
):
    try:
        return await get_similar_instruments(symbol, limit=limit)
    except ValueError as exc:
        detail = public_message(exc, INSTRUMENT_ERRORS, INSTRUMENT_FALLBACK)
        raise PublicHTTPException(status_code=400, detail=detail)


@router.get("/{symbol:path}", response_model=InstrumentDetailResponse)
async def instrument_detail(
    symbol: str,
    range_value: InstrumentRange = Query(default=InstrumentRange.six_months, alias="range"),
):
    try:
        return await get_instrument_detail(symbol, range_value)
    except ValueError as exc:
        detail = public_message(exc, INSTRUMENT_ERRORS, INSTRUMENT_FALLBACK)
        raise PublicHTTPException(status_code=400, detail=detail)
    except AlpacaMarketDataError as exc:
        status_code, detail = market_error(exc, quote_is_bad_request=True)
        raise PublicHTTPException(status_code=status_code, detail=detail)
