# Construction Inventory Control & Blind Audit Suite (v1 — Modular Monolith)

A deterministic, audit-grade warehouse inventory control system built to replace paper pads and spreadsheets across construction warehouses and project sites.

## Core Guarantees

1. **Deterministic Calculations Only:** Zero AI/LLM dependencies. All UOM conversions, moving average cost valuations, stock reservations, and cycle count variances use Python `Decimal` and PostgreSQL `DecimalField`.
2. **Service Layer Isolation & Concurrency Locking:** All stock mutations, reservations, ledger appends, and audit reconciliations live strictly inside `backend/inventory/services.py`, wrapped in `@transaction.atomic` with deterministic `select_for_update()` row locking on `StockBalance` rows.
3. **Immutable Append-Only Ledger:** `StockLedger` and `AuditLog` reject updates and deletions at the model, queryset, Django Admin, and REST API layers. Corrections require a reversing entry with mandatory `reason_code` and `notes`.
4. **Two-Party Handoff State Machine:** Issuing stock reserves `reserved_qty` and generates a persisted Gate Pass (`GIN-YYYY-XXXX`) + QR verification token. Physical `on_hand_qty` only deducts upon `SITE_ENGINEER` QR/tap confirmation, or freezes under `DISPUTED` status until `INVENTORY_MANAGER` resolution.
5. **Strict Blind Audit Security:** Active `CycleCountSession` endpoints omit `expected_base_qty`, `variance_qty`, `variance_pct`, `exceeds_tolerance`, and `unit_cost` for `AUDITOR` users until reviewed and closed. `AUDITOR` roles are blocked from querying live `StockBalance` and `StockLedger` endpoints.
6. **Future BOQ / Planning Hook:** Nullable indexed `project_code` and `boq_line_code` columns exist on `StockHandoff` and `StockLedger` so a future `planning` (BOQ hard limits) module plugs directly into the same PostgreSQL database.

---

## Tech Stack

- **Backend:** Python 3.12, Django 5.1, Django REST Framework, SimpleJWT, Celery + Redis, WeasyPrint, `drf-spectacular` (OpenAPI/Swagger), PostgreSQL 16.
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, React Router, Lucide Icons, `qrcode.react`, `html5-qrcode`.

---

## Quick Start with Docker Compose

1. Copy environment configuration (optional — `docker-compose.yml` provides working development defaults):
   ```bash
   cp .env.example .env
   ```

2. Build and start all services (`db`, `redis`, `backend`, `celery_worker`, `celery_beat`, `frontend`):
   ```bash
   docker compose up --build -d
   ```

3. Run migrations (also executed automatically on backend startup) and seed demo data:
   ```bash
   docker compose exec backend python manage.py migrate
   docker compose exec backend python manage.py seed_demo_data
   ```

4. Access the applications:
   - **Frontend Web / Mobile PWA:** http://localhost:3000
   - **API Swagger Docs:** http://localhost:8000/api/docs/
   - **Django Admin:** http://localhost:8000/admin/

5. Run backend automated tests inside Docker:
   ```bash
   docker compose exec backend pytest
   ```

---

## Local Development on Windows (Without Docker)

### One-Command Launcher with Local PostgreSQL (PowerShell)
```powershell
.\run-local.ps1
```
On first run, if `inventory_db` is not created in your local PostgreSQL service yet, `run-local.ps1` offers to provision `inventory_user` and `inventory_db` via `psql` (prompting once for your `postgres` password). You can also pass `-UseSqlite` (`.\run-local.ps1 -UseSqlite`) to use SQLite instead.
- **Frontend:** http://localhost:5173
- **Backend API & Swagger Docs:** http://127.0.0.1:8000/api/docs/

### Manual Step-by-Step (PowerShell with Local PostgreSQL)

1. Provision the database once in `psql` or pgAdmin:
   ```sql
   CREATE USER inventory_user WITH PASSWORD 'inventory_pass' CREATEDB;
   CREATE DATABASE inventory_db OWNER inventory_user;
   ```
2. Ensure `.env` has `POSTGRES_HOST=localhost`, `USE_SQLITE=False`, and `CELERY_TASK_ALWAYS_EAGER=True` (for Docker Compose, set `POSTGRES_HOST=db` and `CELERY_TASK_ALWAYS_EAGER=False`).

#### Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

python manage.py migrate
python manage.py seed_demo_data
python -m pytest
python manage.py runserver 127.0.0.1:8000
```

#### Frontend (in a second PowerShell terminal)
```powershell
cd frontend
npm install
npm run dev
# Opens on http://localhost:5173 (proxies /api to http://127.0.0.1:8000)
```

---

## Demo User Accounts

All demo users created by `python manage.py seed_demo_data` share the documented test password: **`DemoPass123!`**

| Username | Role | Primary Responsibilities |
|---|---|---|
| `admin` | `ADMIN` | Full access across all screens & Django Admin (`/admin/`) |
| `director` | `DIRECTOR` | Executive KPIs, live balances, variance/dispute oversight, immutable ledger |
| `manager` | `INVENTORY_MANAGER` | Dashboard, SKU/UOM master, blind audit review & adjustments, dispute resolution, ledger reversals |
| `storekeeper` | `STOREKEEPER` | Receive stock (GRN + PDF), issue stock (GIN + QR Gate Pass + PDF) |
| `engineer` | `SITE_ENGINEER` | Mobile handoff confirmation via camera QR scan or tap; flag delivery disputes |
| `auditor` | `AUDITOR` | Blind physical cycle count entry (expected balances strictly hidden) |

---

## End-to-End Verification Workflow

1. **Storekeeper (`storekeeper` / `DemoPass123!`)**
   - Navigate to **Storekeeper Workbench -> Receive Stock (GRN)**.
   - Receive `10 quintal` of `CEM-OPC-50` (`= 20 bag` base UOM preview) into `WH-MAIN` and click **Download / Print PDF GRN**.
   - Switch to **Issue Stock (GIN)**, issue `50 bag` of `CEM-OPC-50` to Site Engineer `engineer` against `PRJ-BOLE-TWR`. Copy or scan the generated on-screen **QR Code** (or download the **PDF Gate Pass**).
2. **Site Engineer (`engineer` / `DemoPass123!`)**
   - Open **Site Confirm**, tap **Scan Gate Pass QR** (or tap **Confirm Exact** on the pending handoff card) to finalize deduction and write the immutable `OUT` ledger entry.
   - Test a discrepancy by tapping **Flag Dispute** on the pre-seeded pending handoff (`HCB-20CM`) and entering an actual quantity + reason.
3. **Auditor (`auditor` / `DemoPass123!`)**
   - Open **Blind Audit**, inspect the assigned `OPEN` session (verify no expected balances appear anywhere), enter physical shelf counts, and submit.
4. **Inventory Manager (`manager` / `DemoPass123!`)**
   - Open **Variances & Disputes** to resolve the disputed handoff and approve & post the blind cycle count variances into `StockLedger`.
   - Open **Stock Ledger** to filter movements, export CSV, or post an append-only reversing entry with `reason_code` and `notes`.
