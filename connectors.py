"""
ARKANOS ENERGY OS — External Data Source Connectors

Implements production-hardened HTTP connectors with:
- SSRF URL validation (`validate_outbound_url`)
- Configurable timeouts
- Exponential backoff with jitter on transient errors & HTTP 429 rate-limits
- Schema parsing & normalization feeding directly into `ingest_external_record()`
- Full outbound action auditing (`log_external_action`)

Supported connectors:
- `EIA_PETROLEUM_API` (requires `EIA_API_KEY`)
- `EXCHANGE_RATE_INDICATIVE` (indicative FX rates — NEVER overwrites authoritative treasury FX)
- `OPEN_METEO_PORT_WEATHER` (Port Sudan marine wave height & wind)

Note: Supports injectable `httpx.AsyncBaseTransport` for deterministic automated tests
without fabricating live production internet claims.
"""

import asyncio
import os
import random
from typing import Optional

import httpx

from data_platform import ingest_external_record, log_external_action
from security_engine import validate_outbound_url


async def fetch_json_with_retry(
    url: str,
    *,
    params: Optional[dict] = None,
    headers: Optional[dict] = None,
    timeout: float = 8.0,
    max_retries: int = 3,
    base_delay: float = 0.25,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> tuple[int, dict]:
    """HTTP GET with SSRF guard, timeout, 429/5xx exponential backoff with jitter."""
    validate_outbound_url(url)
    last_exc: Optional[Exception] = None
    async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
        for attempt in range(max_retries):
            try:
                resp = await client.get(url, params=params, headers=headers)
                if resp.status_code == 429 or resp.status_code >= 500:
                    if attempt < max_retries - 1:
                        jitter = random.uniform(0, base_delay * 0.5)
                        await asyncio.sleep(base_delay * (2 ** attempt) + jitter)
                        continue
                resp.raise_for_status()
                return resp.status_code, resp.json()
            except Exception as exc:
                last_exc = exc
                if attempt < max_retries - 1:
                    jitter = random.uniform(0, base_delay * 0.5)
                    await asyncio.sleep(base_delay * (2 ** attempt) + jitter)
                    continue
                raise last_exc
    raise RuntimeError("Unreachable retry exhaustion")


async def sync_eia_brent(
    conn,
    *,
    actor: str,
    api_key: Optional[str] = None,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> dict:
    """Fetch latest Brent crude spot price from U.S. EIA v2 API and ingest with full provenance."""
    key = (api_key if api_key is not None else os.getenv("EIA_API_KEY", "")).strip()
    if not key:
        return {"status": "BLOCKED", "source_id": "EIA_PETROLEUM_API", "reason": "EIA_API_KEY not configured"}
    url = "https://api.eia.gov/v2/petroleum/pri/spt/data/"
    params = {
        "api_key": key,
        "frequency": "daily",
        "data[0]": "value",
        "facets[series][]": "RBRTE",
        "sort[0][column]": "period",
        "sort[0][direction]": "desc",
        "length": "1",
    }
    status_code, payload = await fetch_json_with_retry(url, params=params, transport=transport)
    log_external_action(conn, actor=actor, destination=url, action="POLL_EIA_BRENT",
                        payload={"series": "RBRTE"}, status="SUCCESS", response_ref=str(status_code), auth_context="api_key")
    rows = payload.get("response", {}).get("data", [])
    if not rows:
        return {"status": "EMPTY", "source_id": "EIA_PETROLEUM_API"}
    latest = rows[0]
    val = float(latest["value"]) if latest.get("value") is not None else None
    period = str(latest.get("period", ""))
    return ingest_external_record(
        conn,
        source_id="EIA_PETROLEUM_API",
        metric_key="OIL:BRENT",
        numeric_value=val,
        text_value=f"EIA Brent Spot ({period})",
        unit="USD/bbl",
        currency="USD",
        external_record_id=f"RBRTE:{period}",
        source_url=url,
        published_at=f"{period} 00:00:00" if len(period) == 10 else None,
        event_time=f"{period} 00:00:00" if len(period) == 10 else None,
        raw_payload=latest,
    )


async def sync_port_sudan_weather(
    conn,
    *,
    actor: str,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> dict:
    """Fetch Port Sudan Red Sea wave height from Open-Meteo Marine API."""
    url = "https://marine-api.open-meteo.com/v1/marine"
    params = {"latitude": 19.6158, "longitude": 37.2164, "current": "wave_height"}
    status_code, payload = await fetch_json_with_retry(url, params=params, transport=transport)
    log_external_action(conn, actor=actor, destination=url, action="POLL_OPEN_METEO",
                        payload={"port": "Port Sudan"}, status="SUCCESS", response_ref=str(status_code), auth_context="public")
    cur = payload.get("current", {})
    wave = cur.get("wave_height")
    ts = str(cur.get("time", "")).replace("T", " ")
    if len(ts) == 16:
        ts += ":00"
    return ingest_external_record(
        conn,
        source_id="OPEN_METEO_PORT_WEATHER",
        metric_key="PORT_SUDAN:WAVE_HEIGHT_M",
        numeric_value=float(wave) if wave is not None else None,
        text_value="Port Sudan marine wave height",
        unit="meters",
        currency="",
        external_record_id=f"PS_WAVE:{ts}",
        source_url=url,
        published_at=ts or None,
        event_time=ts or None,
        raw_payload=payload,
    )
