# -*- coding: utf-8 -*-
import asyncio
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.services.assetfeed import AssetFeedError, fetch_market_sentiment
from app.main import app
from app.routers import integration


def api_body(insufficient=False):
    last = date.today() - timedelta(days=2)
    series = [
        {"day": str(last - timedelta(days=6 - i)), "value": 56 + i} for i in range(7)
    ]
    return {
        "data": {
            "as_of": str(last),
            "current": {"value": 62, "label": "Bullish"},
            "insufficient_data": insufficient,
            "series": series,
        }
    }


def fetch(status, body=None, seen=None):
    def handler(request):
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body)

    return asyncio.run(
        fetch_market_sentiment(
            "AAPL", "stock", "test-key", transport=httpx.MockTransport(handler)
        )
    )


def test_fetch_asks_for_seven_days_and_keeps_what_arrived():
    seen = []

    result = fetch(200, api_body(), seen)

    assert dict(seen[0].url.params) == {
        "class": "stock",
        "identifier": "AAPL",
        "days": "7",
    }
    assert seen[0].headers["authorization"] == "Bearer test-key"
    assert result["latest"] == {"value": 62, "label": "Bullish"}
    assert len(result["series"]) == 7
    assert result["series"][-1]["day"] == result["asOf"]


def test_fetch_gives_no_latest_value_when_data_is_insufficient():
    assert fetch(200, api_body(insufficient=True))["latest"] is None


@pytest.mark.parametrize(
    "status, expected",
    [
        (401, 502),
        (403, 502),
        (402, 429),
        (429, 429),
        (422, 404),
        (302, 502),
        (500, 502),
    ],
)
def test_fetch_maps_errors_without_leaking_the_key(status, expected):
    with pytest.raises(AssetFeedError) as error:
        fetch(status, {"message": "no"})

    assert error.value.status_code == expected
    assert "test-key" not in error.value.detail


def test_fetch_rejects_unexpected_body():
    with pytest.raises(AssetFeedError, match="unexpected"):
        fetch(200, {"data": {}})


def test_route_needs_credential_and_key(monkeypatch):
    calls = []

    async def fake_fetch(symbol, asset_class, api_key):
        calls.append((symbol, asset_class, api_key))
        return {"symbol": symbol}

    monkeypatch.setattr(integration, "fetch_market_sentiment", fake_fetch)
    monkeypatch.setattr(integration.settings, "AINEWSTRACKER_SERVICE_TOKEN", "service")
    monkeypatch.setattr(integration.settings, "ASSETFEED_API_KEY", "")
    client = TestClient(app)
    auth = {"Authorization": "Bearer service"}

    assert client.get("/v1/market-sentiment/aapl").status_code == 401
    assert client.get("/v1/market-sentiment/aapl", headers=auth).status_code == 503

    monkeypatch.setattr(integration.settings, "ASSETFEED_API_KEY", "test-key")
    assert (
        client.get("/v1/market-sentiment/aapl?class=forex", headers=auth).status_code
        == 400
    )
    assert calls == []

    response = client.get("/v1/market-sentiment/aapl", headers=auth)
    assert response.json() == {"symbol": "AAPL"}
    assert calls == [("AAPL", "stock", "test-key")]
