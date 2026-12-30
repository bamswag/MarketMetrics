from __future__ import annotations

from fastapi import APIRouter, Query
from app.schemas.search import CompanySearchResponse, CompanySearchResult
from app.services.search import build_search_result, search_symbol_catalog
from app.services.chart_readiness import get_chart_readiness_batch

router = APIRouter(prefix="/search", tags=["search"])


@router.get("/companies", response_model=CompanySearchResponse)
async def company_search(
    q: str = Query(..., min_length=1, description="Company name or ticker symbol"),
):
    query = q.strip()
    candidates = search_symbol_catalog(query, limit=75)
    built = [build_search_result(item) for item in candidates]
    # Only the leading exact ticker, pair alias or company name merits a
    # separate history request. A fuzzy match must not multiply provider calls.
    verify_missing = None
    if built:
        symbol = built[0]["symbol"]
        name = built[0]["name"].casefold()
        term = query.casefold()
        if term in (symbol.casefold(), symbol.split("/")[0].casefold(), name) or name.startswith(term + " "):
            verify_missing = symbol
    readiness = await get_chart_readiness_batch(
        (result["symbol"] for result in built), verify_missing=verify_missing,
    )
    results = []
    for result in built:
        chart = readiness.get(result["symbol"].upper())
        if not chart or not chart.chartReady:
            continue
        results.append(CompanySearchResult(**result, **chart.model_dump()))
        if len(results) >= 50:
            break
    return CompanySearchResponse(query=query, results=results)
