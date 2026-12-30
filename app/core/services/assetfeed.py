# -*- coding: utf-8 -*-
"""Daily market sentiment from the AssetFeed market-data API.

The index describes the tone of public posts about a single symbol. It is shown
as information only: it is not a price, a forecast or a trading signal, and it
is kept apart from the FinBERT results stored for articles.
"""

from typing import Any, Dict, Optional

import httpx

ASSETFEED_URL = "https://api.assetfeed.com/api/v2/get_market_index"
DAYS = 7
ASSET_CLASSES = ("stock", "etf", "crypto")


class AssetFeedError(Exception):
    """A failed lookup, with the HTTP status the API route should answer with."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


async def fetch_market_sentiment(
    symbol: str,
    asset_class: str,
    api_key: str,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> Dict[str, Any]:
    """Return the latest daily points that AssetFeed has for one symbol."""
    try:
        async with httpx.AsyncClient(timeout=15.0, transport=transport) as client:
            response = await client.get(
                ASSETFEED_URL,
                params={"class": asset_class, "identifier": symbol, "days": DAYS},
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Accept": "application/json",
                },
            )
    except httpx.HTTPError as error:
        raise AssetFeedError(502, "AssetFeed could not be reached") from error

    if response.status_code in (401, 403):
        raise AssetFeedError(502, "AssetFeed rejected ASSETFEED_API_KEY")
    if response.status_code in (402, 429):
        raise AssetFeedError(429, "AssetFeed request limit reached, try again later")
    if response.status_code == 422:
        raise AssetFeedError(404, f"AssetFeed does not know the symbol {symbol}")
    if response.status_code != 200:
        raise AssetFeedError(
            502, f"AssetFeed answered with HTTP {response.status_code}"
        )

    try:
        data = response.json()["data"]
        series = [
            {"day": str(point["day"]), "value": point["value"]}
            for point in data["series"]
            if point["value"] is not None
        ]
        current = data.get("current") or {}
        latest = None
        if not data.get("insufficient_data") and current.get("value") is not None:
            latest = {"value": current["value"], "label": current.get("label")}
        as_of = data.get("as_of")
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise AssetFeedError(502, "AssetFeed sent an unexpected response") from error

    return {
        "symbol": symbol,
        "class": asset_class,
        "source": "AssetFeed",
        "asOf": as_of,
        "latest": latest,
        "series": series,
        "note": "Tone of public posts, for information only. Not a trading signal.",
    }
