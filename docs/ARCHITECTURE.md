# Architecture

This is an overview of how ExTrack is built. The full design, with every
decision and its reasons, is in
[`design-dashboard-spese.md`](design-dashboard-spese.md) (Italian). That
document is the source of truth: if the two disagree, the design document wins.
The `§` references below point to its sections.

---

## 1. Principles

| Principle | What it means in practice |
|---|---|
| **Many sources → one database** (D6) | Each source is an independent adapter. Adding or removing a source never touches the dashboard or the data model. |
| **Adapters never write to the DB** | Adapters only produce `RawTransaction` objects. Everything goes through the ingestion pipeline. |
| **The dashboard reads only the DB** | No external source can break the dashboard. If a source stops working, existing data and manual entry still work. |
| **Every import is reversible** | Each import creates an `import_batch`, supports `dry_run`, and can be undone in one go. |
| **Integer cents, never floats** | `amount_cents: int`; negative = outflow, positive = inflow. |
| **Transfers are not expenses** (D11, D17) | Transfers between own accounts and Trade Republic investment operations have `is_transfer = true` and are excluded from spending stats. |
| **Privacy first** (D15) | Runs on the owner's PC, binds to `127.0.0.1`, keeps secrets in `data/.env`, keeps no real data in the repo. |
| **No lock-in** | Full export to Excel/CSV is always available. |

---

## 2. Component overview

```mermaid
flowchart LR
    subgraph Sources["Sources (adapters)"]
        XLS["Excel history<br/><i>ExcelImporter</i><br/>phase 1"]
        MAN["Manual form<br/><i>ManualEntry</i><br/>phase 1"]
        PDF["Trade Republic PDF<br/><i>TradeRepublicPdfImporter</i><br/>phase 2"]
        CSV["Bank CSV<br/><i>BankCsvImporter</i> + profile<br/>phase 2"]
        OB["Open Banking<br/><i>EnableBankingSync</i><br/>phase 3"]
        INV["Investment snapshots<br/>manual form<br/>phase 4"]
    end

    subgraph Pipeline["Ingestion pipeline"]
        direction TB
        N["1 · Normalize<br/>dates, amounts, text"]
        D["2 · Deduplicate"]
        C["3 · Categorize<br/>rule engine"]
        S["4 · Save<br/>+ import_batch"]
        N --> D --> C --> S
    end

    XLS & MAN & PDF & CSV & OB -- RawTransaction --> N
    INV --> DB
    S --> DB[("SQLite<br/>data/spese.sqlite")]

    DB --> SVC["Services<br/>stats · rules · export · backup"]
    SVC --> API["REST API<br/>FastAPI /api"]
    API <--> UI["SPA<br/>Svelte + ECharts"]

    JOBS["APScheduler<br/>backup · bank sync"] --> SVC
    JOBS --> OB
```

---

## 3. Ingestion pipeline

Every source follows the same flow. A dry run goes through every step except
the final commit and returns the report shown in the import preview.

```mermaid
sequenceDiagram
    actor U as User
    participant API as API (/api/import/*)
    participant A as Adapter
    participant P as Pipeline
    participant DB as Database

    U->>API: upload file (dry_run=true)
    API->>A: parse(file, options)
    A-->>API: RawTransaction[] + warnings
    Note over A: validation fails (layout changed,<br/>totals or balance mismatch)<br/>→ blocking error
    API->>P: run(raw, dry_run=true)
    P->>P: normalize → dedup → categorize
    P-->>API: report (read / new / duplicate / excluded by cutoff / errors)
    API-->>U: preview
    U->>API: confirm (dry_run=false)
    API->>P: run(raw, dry_run=false)
    P->>DB: insert import_batch + transactions
    P-->>U: batch id (can be undone)
```

**Validation per source**

| Source | Blocking checks |
|---|---|
| Excel (§8.1, D26) | Headers match `config.yaml`; per month and section, the sum of the items **read** from the file equals the `SUM` total cached in the file. Blocking on months being imported (and on excluded months with a picked item); a warning on the other excluded months. A per-month check of DB items + new items against the file is a warning only. |
| Trade Republic PDF (§8.2.1) | For every row `previous balance ± amount = reported balance`; inflow/outflow sums equal the summary; last balance equals the closing balance. |
| Bank CSV (§8.2.2–8.2.3) | Profile columns present; formats parse. *(Profiles pending sample files, I5.)* |

**Excel/bank cutoff (D19).** Before `CUTOFF_DATE` the Excel history is the
source of truth, and from that date on the bank statements are. The cutoff is
the first day of the month after the app goes into use (the Excel is kept up
to then, since it also holds cash and other-card spending); it must be the
first day of a month, and until the switch it holds a provisional value. Items on the
wrong side of the cutoff appear in the preview as "excluded" and can be picked
one by one: Excel items picked after the cutoff go on the "Contanti" account
(D23), so they never look like duplicates of bank movements. Manual entry
works for any date.

**Excel reimport (D26).** Importing the same workbook again, unchanged or
updated, is never rejected: the preview marks already imported items (D22
multiset; D23 items are matched against "Contanti" transactions from an
Excel batch) and confirm is disabled when nothing is new. DB items no longer
in the file are listed as a warning and never deleted automatically.
`dedup_hash` is computed once at import and never recomputed on user edits.

**Reading amounts and text (D29).** `ingestion/parsing.py` holds the shared
rules (design §7). Decimals may follow a comma or, when it is the only
separator, a dot: `12,50` and `12.50` are equal, while `1.234` is 1234 €. The
cases live in `backend/tests/fixtures/amounts_it.json`: the manual form will
follow the same rules, and its tests will reuse that file. Text comparison ignores case
and extra spaces, but not accents. Stored hashes depend on it, so changing it
means recomputing them.

---

## 4. Data model

```mermaid
erDiagram
    accounts ||--o{ transactions : holds
    accounts ||--o{ import_batches : "imported into"
    accounts ||--o{ investment_snapshots : "valued by"
    accounts ||--o{ investment_transactions : "trades on"
    accounts ||--o{ bank_connections : "synced via"
    categories ||--o{ categories : "parent of"
    categories ||--o{ transactions : classifies
    categories ||--o{ categorization_rules : "set by"
    import_batches ||--o{ transactions : created

    accounts {
        int id PK
        text name UK
        enum type "bank | card | cash | broker"
        text institution
        text iban_masked "last digits only"
        text provider_ref
    }
    categories {
        int id PK
        text name UK
        int parent_id FK "two levels at most"
        enum default_kind "recurring | extraordinary"
        text color
        text icon
        bool archived
    }
    transactions {
        int id PK
        int account_id FK
        date booking_date
        enum date_precision "day | month"
        text raw_type
        int balance_after_cents
        date value_date
        int amount_cents "negative = outflow"
        text currency
        text description_raw "never modified"
        text merchant
        int category_id FK "null = to categorize"
        enum kind "null = inherit"
        bool is_transfer
        enum status "booked | pending"
        enum source "excel_import | bank_pdf | bank_csv | open_banking | manual"
        text external_id
        text dedup_hash
        bool category_locked
        text notes
        int import_batch_id FK
        datetime created_at "UTC"
        datetime updated_at "UTC"
    }
    categorization_rules {
        int id PK
        int priority
        enum field "merchant | description_raw"
        enum match_type "contains | equals | regex"
        text pattern
        int amount_min_cents
        int amount_max_cents
        int account_id FK
        int set_category_id FK
        enum set_kind
        bool set_is_transfer
        text set_merchant
        bool enabled
    }
    import_batches {
        int id PK
        enum source "same values as transactions.source"
        int account_id FK
        text filename
        text file_sha256 "indexed, not unique"
        date period_start
        date period_end
        datetime started_at "UTC"
        datetime finished_at "UTC"
        int rows_read
        int rows_imported
        int rows_duplicate
        int rows_skipped
        int rows_error
        json error_log
    }
    bank_connections {
        int id PK
        text provider "phase 3"
        text aspsp_name
        text session_id
        text account_uid
        datetime consent_valid_until
        datetime last_sync_at
    }
    investment_snapshots {
        int id PK
        int account_id FK
        date snapshot_date "unique per account"
        int market_value_cents
        int invested_cents
        int cash_cents
        enum source "manual | pytr"
    }
    investment_transactions {
        int id PK
        int account_id FK
        date date
        enum type
        text isin
        text instrument_name
        int amount_cents
        text raw_type
    }
```

Constraints: `UNIQUE(account_id, source, external_id)` when `external_id` is
not null (D24); indexes on `booking_date`, `category_id`, `dedup_hash` (not
unique: identical expenses on the same day or month are legitimate, D22). Foreign keys have no
`ON DELETE CASCADE`: undoing a batch deletes its transactions and then the batch
record (D21) in explicit service code. Trade Republic is a single account
holding card expenses and investments; the Excel history goes on it too (D20),
except items picked after the cutoff, which go on "Contanti" (D23).
Every schema change goes through an Alembic migration (`backend/migrations/`).

---

## 5. Deduplication (§9)

```mermaid
flowchart TD
    T[Incoming transaction] --> F{Statement with same<br/>file_sha256 already imported?}
    F -- yes --> R[Reject whole file]
    F -- no --> E{"(account, source, external_id)<br/>exists?"}
    E -- yes --> UPD[Update e.g. pending → booked,<br/>or ignore]
    E -- no --> H{"dedup_hash multiset match?<br/>account, date, amount,<br/>normalized description"}
    H -- yes --> SKIP[Certain duplicate: skip]
    H -- no --> COV{Day already covered by a<br/>statement batch of the same account?}
    COV -- yes --> MS{"Matches (date, amount)<br/>multiset?"}
    MS -- yes --> SKIP
    MS -- no --> ASK[Show in dry run<br/>for confirmation]
    COV -- no --> X{Other source: same amount,<br/>±3 days, same account?}
    X -- yes --> PROP[Save + propose<br/>'possible duplicate'<br/>merge / keep both]
    X -- no --> NEW[Import as new]
```

Data from different sources is never merged automatically. Excel and bank data
are never matched at all, because the cutoff date keeps them apart.

---

## 6. Categorization (§10)

- Rules are evaluated by `priority`, and the first match sets category, kind,
  merchant and `is_transfer`.
- With no match, `category_id = null` and the transaction goes to the **"Da
  categorizzare"** queue.
- A manual category choice sets `category_locked = true`. The app then offers
  to create a rule from it in one click.
- Rules never overwrite locked transactions. Re-applying rules to history
  always shows a preview first.
- Trade Republic movements are classified by **movement type**, not by
  description (`config.yaml → bank_profiles`):

| Type | Classification |
|---|---|
| Transazione con carta | expense, category from merchant rules |
| Commercio (buy, sell, savings plan) | investment, `is_transfer = true` |
| Bonifico | inflow → income, outflow → expense; to or from the account holder → transfer |
| Interessi / Premio | income |
| Imposte | expense |
| unknown | "Da categorizzare" + warning, **never dropped** |

---

## 7. Deployment (D15, §6.2)

```mermaid
flowchart LR
    subgraph PC["Owner's PC — Windows 11"]
        BAT["start.bat"] --> MIG["alembic upgrade head"] --> SRV
        SRV["uvicorn · FastAPI<br/>127.0.0.1:8000<br/>API + frontend/dist"]
        SRV --- DATA[("data/<br/>spese.sqlite · .env")]
        SRV -- "startup + daily<br/>rotated, keep 30" --> BK[("BACKUP_DIR<br/>external drive /<br/>synced folder")]
        BR["Browser"] --> SRV
    end
    PHONE["Phone on home Wi-Fi"] -. "phase 6 (nice to have):<br/>LISTEN_LAN=true + login" .-> SRV
    SRV -. "phase 3, HTTPS" .-> EB["Enable Banking API"]
```

- **One process** serves both the API and the compiled SPA.
- **No always-on jobs.** Backup (and bank sync in phase 3) runs at startup if it
  is overdue, then periodically while the app stays open.
- **Portable.** Paths are configurable and use `pathlib`, file I/O is
  `utf-8`, and nothing is OS-specific, so the app can move to a home server or a
  VPS without a rewrite.

---

## 8. Code layout

```
backend/
  app/
    main.py          FastAPI app: /api routes + static frontend
    __main__.py      launcher used by start.bat (host/port from settings)
    config.py        Settings (data/.env) + config.yaml loader
    api/             routers: HTTP only, no business logic
    models/          SQLAlchemy models (Base with naming convention)
    ingestion/
      adapters/      one module per source → RawTransaction
      parsing.py     Italian amounts, month names, text normalization
      pipeline       normalize → dedup → categorize → save
    services/        stats, rules engine, export, backup
    jobs/            APScheduler jobs
  migrations/        Alembic
  tests/             pytest; fixtures generated by scripts, fake data only
frontend/            Svelte + Vite + ECharts SPA (Italian UI)
config.yaml          source layouts, column mappings, bank profiles
.env.example         template for data/.env
data/                DB, backups, .env (git-ignored)
docs/                design document + this file
```

Dependencies point one way: `api → services / ingestion → models`. Services and
ingestion can be tested without FastAPI.

---

## 9. API surface (§12)

| Area | Endpoints |
|---|---|
| Health | `GET /api/health` |
| Transactions | `GET/POST /api/transactions`, `PATCH/DELETE /api/transactions/{id}`, `GET /api/transactions/duplicates`, `POST …/duplicates/{id}/resolve` |
| Categories & rules | `GET /api/categories?include_archived=&order=name\|recent`, `POST /api/categories`, `PATCH /api/categories/{id}` (archive, no delete), `/api/rules`, `POST /api/rules/apply?dry_run=true` |
| Accounts | `GET /api/accounts?order=name\|recent` (read-only) |
| Import | `POST /api/import/excel` (multipart: `file`, `dry_run`, `year`, `mapping`, `selected`, `expected_sha256`), `POST /api/import/bank-statement?account=&format=pdf\|csv&dry_run=`, `GET /api/import/batches`, `DELETE /api/import/batches/{id}` |
| Stats | `GET /api/stats/summary?month=YYYY-MM`; `/by-category`, `/trend`, `/kind-split` with `?from=YYYY-MM&to=YYYY-MM` (whole months, inclusive) |
| Investments | `/api/investments/snapshots`, `/api/investments/performance` |
| Sync | `POST /api/sync/bank`, `GET /api/sync/status` (phase 3) |
| Export | `GET /api/export?format=xlsx\|csv` |
| Backups | `GET /api/backups` (status and list), `POST /api/backups` (back up now) |

Spending stats always exclude `is_transfer = true` and income. The calculations
(D28) are defined in design §11.1; in short:

- **Average:** the 12 months before the selected one, counting only months with
  at least one expense. An empty month means missing data, not zero spending.
- **Previous month:** always the whole month. A missing comparison is `null`
  in the API and "n/d" in the UI, never 0.
- **By category:** totals roll up to the parent category, with a breakdown by
  child. Categories have two levels at most.
- **No silent exclusions:** expenses without a category or a kind go into the
  "Da categorizzare" and "Non definito" groups.
- **Trend:** the 12 months ending with the selected one; empty months are 0.
- **Refunds:** from phase 2, a positive amount in an expense category reduces
  that category in the month it arrives. In phase 1 positive amounts are
  excluded, and a negative amount in the Excel file is a blocking error.

Phase 1 decisions (D27):

- **Excel import is stateless.** The commit uploads the file again with the
  same parameters, and the server checks that its sha256 matches the dry run.
  Uploaded files are never written to disk.
- **Editable fields.** Category, kind, merchant, notes and `is_transfer` are
  always editable. Date, amount, account and `description_raw` are editable
  only for `source = manual`. `dedup_hash` is never recomputed (D26).
- **"Recent" order.** Categories and accounts are ordered by their latest
  `manual` transaction, computed on the server; there is no extra column.
- **Manual entry** never drops duplicates: two identical coffees are two
  expenses.
- **Backups** can be checked and run from Settings; restoring is manual, with
  the app closed.

---

## 10. Security (§13)

- Binds to `127.0.0.1` by default. `LISTEN_LAN=true` binds to `0.0.0.0` and
  **requires** login: an argon2/bcrypt password hash, an `HttpOnly` session
  cookie, and rate limiting. Phone access is a phase 6 nice to have (D25):
  until login exists, the launcher refuses to start in LAN mode.
- The app is never exposed to the Internet. If it moves to a server, it goes
  behind a VPN with HTTPS.
- Secrets live only in `data/.env` or key files under `data/`. They never go in
  code, logs, the frontend or git.
- Logs contain no full IBANs and no transaction descriptions, except at debug
  level.
- Real Excel and PDF files are git-ignored. Test fixtures are generated by
  scripts with invented data.

---

## 11. Roadmap (§15)

| Phase | Scope | Status |
|---|---|---|
| 0 | Gather requirements, decisions D1–D19 | ✅ done |
| **1 — MVP** | DB, Excel import, manual entry, categories, basic dashboard, export, backup, launcher | 🚧 **current** |
| 2 | Trade Republic PDF, then TR CSV and Intesa CSV; rule engine; "Da categorizzare" queue; full dedup | planned |
| 3 | Open Banking sync via Enable Banking (Intesa) | planned |
| 4 | Investment snapshots with reminders | planned |
| 5 | Budgets, recurrence detection, missing-recurring alerts | planned |
| 6 — nice to have | Phone use on the home Wi-Fi: mandatory login for LAN access (D25) | after phases 1–5 |
| Out of scope | `pytr`, Google Pay API, Android notifications, GoCardless, cloud deployment | — |

Open items: I5 (sample TR CSV and Intesa exports), I6 (TR coverage on Enable
Banking).
