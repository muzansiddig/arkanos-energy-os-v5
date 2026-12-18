# ARKANOS ENERGY OS — Data Freshness & Staleness Policy

## Freshness States (`compute_freshness()` in `data_platform.py`)

| State | Age Threshold (relative to source TTL) | `is_stale` | UI Indicator |
|---|---|---|---|
| `FRESH` | `<= 25%` of TTL | `false` | Green (`ok`) |
| `RECENTLY_UPDATED` | `25% – 100%` of TTL | `false` | Green (`ok`) |
| `DELAYED` | `100% – 200%` of TTL | `true` | Amber (`warn`) |
| `STALE` | `200% – 600%` of TTL | `true` | Amber (`warn`) |
| `EXPIRED` | `> 600%` of TTL | `true` | Amber (`warn`) |
| `UNAVAILABLE` / `UNVERIFIED` | Missing timestamp or unverified source | `true` | Amber (`warn`) |

## Default Category TTLs
`INTERNAL_OPERATIONAL`: `300s` · `MARITIME_AIS`: `1,800s` · `FX_FINANCIAL` & `WEATHER`: `3,600s` · `NEWS_GEO`: `7,200s` · `ENERGY_MARKET`: `14,400s` · `PORTS_LOGISTICS`: `21,600s` · `SUPPLIER_INTEL`: `86,400s`.

Every record returned by `GET /api/data/market`, `GET /api/data/sources`, `GET /api/data/lineage/{id}`, and `POST /api/ai/query` exposes explicit `freshness_state`, `age_sec`, and `is_stale` (`test_ent_05`). Stale data is NEVER presented as live.
