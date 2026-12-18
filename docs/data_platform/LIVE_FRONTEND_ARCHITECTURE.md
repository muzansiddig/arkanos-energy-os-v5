# ARKANOS ENERGY OS — Live Frontend Architecture

Implemented in `UI_HTML` (`arkanos_energy_os_v5_0.py`) backed by `GET /api/events/stream`.

## Real-Time UX Capabilities
- **SSE Subscription (`connectLiveEvents()`)**: Connects authenticated users via `EventSource('/api/events/stream')`, receiving permission-filtered `payment.created`, `payment.approved`, `payment.reversed`, `fx.updated`, `market.ingested`, and `anomaly.detected` events.
- **Live Connection Indicator (`#sse_badge`)**: Displays `متصل مباشر` (green) when connected and `إعادة الاتصال...` (amber) during network interruption while preserving the last valid screen state and automatically reconnecting with `Last-Event-ID` event reconciliation.
- **Freshness & Source Panel (`#pnl_intel`)**: Displays registered data sources, status, explicit freshness/stale badges (`FRESH` vs `STALE`/`UNVERIFIED`), reliability score, open security anomalies (CEO only), and a read-only AI analytical query bar (`askAi()`).
