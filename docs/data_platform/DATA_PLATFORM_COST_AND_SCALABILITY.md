# ARKANOS ENERGY OS — Data Platform Cost & Scalability Analysis

## Provider Cost Tiers (Realistic Estimates — Verify Against Provider Pricing Before Contracting)

| Provider Category | Example Provider | Tier | Typical Cost | Polling Strategy |
|---|---|---|---|---|
| Energy Benchmarks | U.S. EIA Open Data | `FREE` | \$0/mo (free API key, 5,000 req/hr) | 1–2 polls/day (daily spot updates) |
| Macro Commodities | World Bank Pink Sheet | `FREE` | \$0/mo (CC-BY-4.0) | Weekly/Monthly poll |
| Indicative FX | Open Exchange / Frankfurter / ER-API | `FREE` / `FREEMIUM` | \$0–\$30/mo | Hourly poll with local cache |
| Marine / Port Weather | Open-Meteo Marine | `FREEMIUM` | \$0 non-commercial / ~\$30–\$100/mo commercial | Hourly poll for Port Sudan coordinates |
| Commercial AIS Maritime | MarineTraffic / Spire | `PAID` | ~\$200–\$1,000+/mo (per vessel/area credits) | On-demand vessel lookup for active B2B shipments only |
| Commercial Refined Pricing | Platts / Argus | `PAID` (Enterprise) | Custom enterprise license | Daily benchmark ingestion |

## Cost-Control Engineering Built In
- Content-hash deduplication & `Idempotency-Key` prevent duplicate storage/processing.
- Per-source `expected_interval_sec` & `quota_limit`/`quota_used` tracking prevent excessive polling.
- PostgreSQL 16 + optional Redis scales cleanly from single-node (<50 users) to multi-worker (>500 concurrent users) without architectural rewrite.
