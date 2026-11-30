# Google Sheets Schema — Dukaan Voice

Create one Google Spreadsheet with **four tabs** using these exact names and header rows (Row 1).

## 1. `Inventory`
| Column | Type | Required | Notes |
|---|---|---|---|
| `sku` | string | yes | Unique item code (e.g., `SKU-001`). Keep sorted or indexed in backend cache. |
| `item_name` | string | yes | Canonical display name (e.g., `Cheeni (Sugar)`). |
| `aliases` | string | no | Comma-separated Hindi/Hinglish/English variants (e.g., `cheeni,chini,sugar,shakkar`). |
| `qty` | number | yes | Current stock quantity. |
| `unit` | string | yes | Unit label (`kg`, `litre`, `packet`, `piece`). |
| `reorder_level` | number | yes | Threshold at or below which `low_stock` is `true`. |
| `supplier` | string | no | Primary supplier name/contact reference. |

## 2. `Ledger`
| Column | Type | Required | Notes |
|---|---|---|---|
| `entry_id` | string | yes | `L-<idempotency_key>` |
| `date` | ISO-8601 string | yes | Timestamp from `$now.toISO()` |
| `customer` | string | yes | Customer display name (e.g., `Sharma ji`). |
| `type` | enum | yes | `credit_given` (increases udhaar) or `payment_received` (reduces udhaar). |
| `amount` | number | yes | Positive amount in INR (`0 < amount <= 50000`). |
| `note` | string | no | Short item/context note (max 200 chars). |
| `idempotency_key` | string | yes | Unique write key preventing duplicate ledger rows. |

## 3. `Reorders`
| Column | Type | Required | Notes |
|---|---|---|---|
| `request_id` | string | yes | `R-<idempotency_key>` |
| `date` | ISO-8601 string | yes | Timestamp from `$now.toISO()` |
| `item` | string | yes | Requested item name (max 80 chars). |
| `qty` | integer | yes | Integer `1..1000`. |
| `status` | string | yes | `pending_owner_send` on creation. |
| `idempotency_key` | string | yes | Unique write key preventing duplicate reorder rows. |

## 4. `AuditLog`
| Column | Type | Required | Notes |
|---|---|---|---|
| `timestamp` | ISO-8601 string | yes | Execution timestamp. |
| `idempotency_key` | string | yes | Lookup key checked before tool execution. |
| `session_id` | string | yes | Voice session identifier. |
| `tool` | string | yes | One of the 4 declared tool names. |
| `args` | JSON string | yes | Validated tool arguments. |
| `status` | string | yes | `ok`, `not_found`, `ambiguous`, or `error`. |
| `result` | JSON string | yes | Exact response payload returned to FastAPI (used on replay). |

## Indexing, Caching & Scale Notes (High-Concurrency / Crowd Use)

Google Sheets does not support native SQL B-tree indexes, and Google Sheets API imposes read/write quotas per project/user. To keep response times fast under crowd load:

1. **Logical Index Keys**: `sku` (Inventory), `idempotency_key` (AuditLog, Ledger, Reorders), and normalized lowercase `customer` / `aliases` are treated as primary lookup keys.
2. **Backend TTL Read Cache**: FastAPI caches read-only lookups (`check_stock`, `get_customer_balance`, low-stock panel, audit feed) in memory for `READ_CACHE_TTL_SECONDS` (default 15s) and immediately invalidates the corresponding customer/inventory cache key on a confirmed write.
3. **Upgrade Path**: When a single shop exceeds ~5,000 ledger rows or multi-shop concurrency requires true B-tree indexes, migrate the 4 sheets 1-for-1 to PostgreSQL with indexes on `(customer)`, `(idempotency_key UNIQUE)`, and `(item_name)` without changing the FastAPI or Gemini tool contract.
