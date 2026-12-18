# ARKANOS ENERGY OS — External Data Source Catalog

*Honesty Disclosure: No external commercial API credentials are hardcoded or fabricated. External providers are pre-registered in `data_sources` as `PENDING_VERIFICATION` or `DISABLED` until real credentials and licensing agreements are configured.*

| Category | Provider / Source | Access & Auth | Update Cadence | Cost / Licensing | Notes & Distinction |
|---|---|---|---|---|---|
| **Energy & Commodities** | U.S. EIA Open Data (`api.eia.gov/v2/petroleum/pri/spt/data/`) | REST Polling / Free API Key | Daily/Weekly spot benchmarks | Free (Public Domain) | Official benchmark (Brent, WTI, ULSD); NOT real-time tick data |
| **Energy & Commodities** | World Bank Pink Sheet (`api.worldbank.org/v2/sources/2`) | REST Polling / None | Monthly | Free (CC-BY-4.0) | Macro reference benchmark; fallback for historical trends |
| **Energy & Commodities** | Commercial Platts / Argus / ICE Feeds | Licensed REST/WebSocket | Intraday / Daily | Paid Enterprise License | Required for executable regional EN590 / CIF Port Sudan pricing |
| **Foreign Exchange** | ARKANOS Treasury Desk (`INTERNAL_TREASURY_FX`) | Internal CEO Manual (`POST /api/fx`) | On-demand | Internal (`ACTIVE`) | Authoritative commercial conversion rate (USD=1, SAR=3.75, AED=3.6725, SDG manual) |
| **Foreign Exchange** | Indicative FX API (`open.er-api.com/v6/latest/USD`) | REST Polling / Free or API Key | Hourly/Daily | Freemium | **Indicative only — NEVER used automatically as executable commercial rate** |
| **Maritime & AIS** | MarineTraffic / Spire Maritime / VesselFinder | Licensed REST/Polling | 15–60 min | Paid Commercial License | `DISABLED` until licensed; live tracking NOT claimed without paid AIS feed |
| **Ports & Weather** | Open-Meteo Marine API (`marine-api.open-meteo.com/v1/marine`) | REST Polling / None (non-commercial) | Hourly | Freemium (Paid for commercial) | Red Sea / Port Sudan wave height & wind forecasts |
| **News & Geopolitics** | Official OPEC / Port Authority / Sanctions (OFAC/EU) feeds | RSS / Structured API | Periodic | Free / Official | Reported news NEVER auto-converted into confirmed operational facts |
