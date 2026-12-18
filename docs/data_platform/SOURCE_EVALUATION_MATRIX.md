# ARKANOS ENERGY OS — Source Evaluation Matrix

| Source ID | Provenance Tier | Freshness Cadence | Reliability (0–1) | Coverage | Cost Tier | Fallback | Readiness Status |
|---|---|---|---|---|---|---|---|
| `INTERNAL_TREASURY_FX` | `OFFICIAL_BENCHMARK` (Internal) | On-demand (`86400s` TTL) | `0.95` | USD/SAR/AED/SDG | `INTERNAL` | None | `ACTIVE` (Verified) |
| `EIA_PETROLEUM_API` | `OFFICIAL_BENCHMARK` | Daily (`86400s`) | `0.95` | Global Crude/Diesel | `FREE` | `WORLD_BANK_COMMODITIES` | `PENDING_VERIFICATION` (needs API key) |
| `WORLD_BANK_COMMODITIES` | `OFFICIAL_BENCHMARK` | Monthly (`2592000s`) | `0.90` | Global Macro | `FREE` | None | `PENDING_VERIFICATION` |
| `EXCHANGE_RATE_INDICATIVE` | `INDICATIVE` | Hourly (`3600s`) | `0.70` | Global FX | `FREEMIUM` | `INTERNAL_TREASURY_FX` | `PENDING_VERIFICATION` |
| `MARITIME_AIS_COMMERCIAL` | `VERIFIED_API` | 30 min (`1800s`) | `0.85` | Red Sea / Port Sudan | `PAID` | None | `DISABLED` (requires license) |
| `OPEN_METEO_PORT_WEATHER` | `SOURCE_REPORTED` | Hourly (`3600s`) | `0.80` | Port Sudan / Red Sea | `FREEMIUM` | None | `PENDING_VERIFICATION` |

**Reliability Scoring Methodology**: Derived explicitly from 3 documented criteria: (1) Institutional provenance (`OFFICIAL_BENCHMARK` = base `0.90–0.95`, `VERIFIED_API` = `0.80–0.85`, `SOURCE_REPORTED` = `0.75–0.80`, `INDICATIVE` = `0.60–0.70`), (2) historical availability/error rate (`last_success_at` vs `last_failure_at`), and (3) cross-source corroboration spread (`reconciliation_decisions.spread_pct`).
