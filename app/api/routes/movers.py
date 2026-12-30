from __future__ import annotations

from fastapi import APIRouter, Query
from app.core.errors import INTERNAL_ERROR, MARKET_UNAVAILABLE, PublicHTTPException

from app.integrations.alpaca.client import AlpacaMarketDataError
from app.schemas.movers import (
    MAX_MOVERS_LIMIT,
    FeaturedMoverAsset,
    FeaturedMoverDirection,
    FeaturedMoverPeriod,
    FeaturedMoverResponse,
    MoversResponse,
)
from app.services.market_overview import get_featured_mover, get_market_movers

router = APIRouter(prefix="/movers", tags=["Movers"])


@router.get("/featured", response_model=FeaturedMoverResponse)
async def get_featured_mover_route(
    period: FeaturedMoverPeriod = Query(default=FeaturedMoverPeriod.week),
    direction: FeaturedMoverDirection = Query(default=FeaturedMoverDirection.gainer),
    asset: FeaturedMoverAsset = Query(default=FeaturedMoverAsset.all),
):
    try:
        return await get_featured_mover(
            period=period,
            direction=direction,
            asset=asset,
        )
    except AlpacaMarketDataError:
        raise PublicHTTPException(status_code=502, detail=MARKET_UNAVAILABLE)
    except Exception:
        raise PublicHTTPException(status_code=500, detail=INTERNAL_ERROR)


@router.get("/", response_model=MoversResponse)
async def get_movers(limit: int = Query(default=5, ge=1, le=MAX_MOVERS_LIMIT)):
    try:
        return await get_market_movers(limit)
    except AlpacaMarketDataError:
        raise PublicHTTPException(status_code=502, detail=MARKET_UNAVAILABLE)
    except Exception:
        raise PublicHTTPException(status_code=500, detail=INTERNAL_ERROR)
