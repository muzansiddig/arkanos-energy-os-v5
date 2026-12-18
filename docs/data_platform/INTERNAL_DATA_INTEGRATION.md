# ARKANOS ENERGY OS — Internal Data Integration

## Canonical Cross-Module Integration Contracts
- **Deals ↔ Finance**: Deal collections derive solely from confirmed `payments` (`category='DEAL_RECEIPT'`), updating `deals.paid_amount` and `deals.settlement_status` using frozen `fx_snapshot_id` / `fx_snapshot_json`.
- **Trips ↔ Finance**: Freight collections derive solely from confirmed `payments` (`category='FREIGHT_RECEIPT'`), updating `trips.payment_collected`.
- **Suppliers ↔ Finance**: `SUPPLIER_PAYMENT` enforces valid `supplier_id` foreign key (`ON DELETE RESTRICT`).
- **FX ↔ All Modules**: `POST /api/fx` updates live `fx_rates`, appends an immutable `fx_snapshots` record, triggers `UNUSUAL_FX_SWING` anomaly evaluation, and broadcasts `fx.updated` over SSE.
- **External Data ↔ Internal Finance Guardrail**: External market/FX data informs dashboards, deals, and read-only AI queries (`POST /api/ai/query`), but NEVER directly modifies confirmed payments, account balances, or deal settlements.
