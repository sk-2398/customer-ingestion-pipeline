# Customer Data Pipeline

A three-service Docker application that demonstrates a data ingestion pipeline:

```
Flask Mock Server (port 5000)
        │  JSON customer records
        ▼
FastAPI Pipeline Service (port 8000)
        │  dlt + SQLAlchemy upsert
        ▼
PostgreSQL (port 5432)
```

---

## Prerequisites

| Tool | Version |
|------|---------|
| Docker Desktop | running |
| docker-compose | v2+ |
| (optional) Python | 3.10+ for local dev |

---

## Project Structure

```
project-root/
├── docker-compose.yml
├── README.md
├── mock-server/
│   ├── app.py                 # Flask REST API
│   ├── data/customers.json    # 22 customer records
│   ├── Dockerfile
│   └── requirements.txt
└── pipeline-service/
    ├── main.py                # FastAPI app
    ├── database.py            # SQLAlchemy engine + session
    ├── models/
    │   ├── __init__.py
    │   └── customer.py        # ORM model
    ├── services/
    │   ├── __init__.py
    │   └── ingestion.py       # dlt source + upsert logic
    ├── Dockerfile
    └── requirements.txt
```

---

## Quick Start

```bash
# 1. Clone / navigate to project root
cd project-root

# 2. Build and start all services
docker-compose up --build -d

# 3. Wait ~15 s for health checks to pass, then test
```

---

## API Reference

### Flask Mock Server — `http://localhost:5000`

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/health` | Service health check |
| GET | `/api/customers?page=1&limit=10` | Paginated customer list |
| GET | `/api/customers/{id}` | Single customer or 404 |

**Paginated response shape**
```json
{
  "data": [...],
  "total": 22,
  "page": 1,
  "limit": 10,
  "pages": 3
}
```

---

### FastAPI Pipeline Service — `http://localhost:8000`

Interactive docs available at **`http://localhost:8000/docs`**

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/health` | Service health check |
| POST | `/api/ingest` | Fetch all Flask data → upsert into PostgreSQL |
| GET | `/api/customers?page=1&limit=10` | Paginated results from the database |
| GET | `/api/customers/{id}` | Single customer from the database or 404 |

**Ingest response**
```json
{ "status": "success", "records_processed": 22 }
```

---

## Test Commands

```bash
# ── Flask Mock Server ──────────────────────────────────────────────────────
# Health
curl http://localhost:5000/api/health

# Paginated list (first 5 records)
curl "http://localhost:5000/api/customers?page=1&limit=5"

# Single customer
curl http://localhost:5000/api/customers/CUST-001

# 404 example
curl http://localhost:5000/api/customers/CUST-999


# ── FastAPI Pipeline Service ───────────────────────────────────────────────
# Health
curl http://localhost:8000/api/health

# Ingest all data from Flask into PostgreSQL
curl -X POST http://localhost:8000/api/ingest

# Paginated results from the database
curl "http://localhost:8000/api/customers?page=1&limit=5"

# Single customer from the database
curl http://localhost:8000/api/customers/CUST-001
```

---

## Database Schema

```sql
CREATE TABLE customers (
    customer_id    VARCHAR(50)    PRIMARY KEY,
    first_name     VARCHAR(100)   NOT NULL,
    last_name      VARCHAR(100)   NOT NULL,
    email          VARCHAR(255)   NOT NULL,
    phone          VARCHAR(20),
    address        TEXT,
    date_of_birth  DATE,
    account_balance DECIMAL(15,2),
    created_at     TIMESTAMP
);
```

---

## Stopping the Services

```bash
docker-compose down          # stop containers
docker-compose down -v       # stop + remove volumes (wipes DB)
```

---

## Design Notes

* **Pagination** – The ingestion service loops through Flask pages automatically using `page` + `limit` query params until all records are fetched.
* **Upsert** – PostgreSQL `INSERT … ON CONFLICT (customer_id) DO UPDATE` ensures running `/api/ingest` multiple times is idempotent.
* **dlt integration** – `services/ingestion.py` defines a `@dlt.source` / `@dlt.resource` for the Flask API, demonstrating the dlt pattern alongside the direct SQLAlchemy upsert used by the endpoint.
* **Health checks** – docker-compose waits for each service to be healthy before starting dependents, preventing race conditions.
