import os
import logging
from datetime import datetime, date
from decimal import Decimal
from typing import Optional

import httpx
import dlt
from dlt.sources import DltResource
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert as pg_insert

from models.customer import Customer

logger = logging.getLogger(__name__)

MOCK_SERVER_URL = os.getenv("MOCK_SERVER_URL", "http://mock-server:5000")
PAGE_SIZE = 10


# ---------------------------------------------------------------------------
# dlt source: fetches all pages from the Flask mock server
# ---------------------------------------------------------------------------

@dlt.source
def flask_customers_source(base_url: str = MOCK_SERVER_URL):
    """dlt source that yields customer records from the Flask API."""

    @dlt.resource(name="customers", write_disposition="merge", primary_key="customer_id")
    def customers_resource():
        page = 1
        while True:
            url = f"{base_url}/api/customers"
            response = httpx.get(url, params={"page": page, "limit": PAGE_SIZE}, timeout=30)
            response.raise_for_status()
            payload = response.json()

            records = payload.get("data", [])
            if not records:
                break

            yield records

            total = payload.get("total", 0)
            fetched_so_far = (page - 1) * PAGE_SIZE + len(records)
            if fetched_so_far >= total:
                break

            page += 1

    return customers_resource


# ---------------------------------------------------------------------------
# Core ingestion logic using SQLAlchemy upsert
# ---------------------------------------------------------------------------

def _parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def _parse_timestamp(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except (ValueError, TypeError):
            continue
    return None


def fetch_all_customers_from_flask() -> list[dict]:
    """Fetch every customer record from the Flask mock server, handling pagination."""
    all_records: list[dict] = []
    page = 1

    while True:
        url = f"{MOCK_SERVER_URL}/api/customers"
        response = httpx.get(url, params={"page": page, "limit": PAGE_SIZE}, timeout=30)
        response.raise_for_status()
        payload = response.json()

        records = payload.get("data", [])
        if not records:
            break

        all_records.extend(records)

        total = payload.get("total", 0)
        if len(all_records) >= total:
            break

        page += 1

    logger.info(f"Fetched {len(all_records)} total records from Flask mock server.")
    return all_records


def upsert_customers(db: Session, records: list[dict]) -> int:
    """
    Upsert customer records into PostgreSQL.
    Uses INSERT … ON CONFLICT (customer_id) DO UPDATE to handle duplicates.
    Returns the number of records processed.
    """
    if not records:
        return 0

    rows = []
    for r in records:
        rows.append({
            "customer_id": r.get("customer_id"),
            "first_name": r.get("first_name"),
            "last_name": r.get("last_name"),
            "email": r.get("email"),
            "phone": r.get("phone"),
            "address": r.get("address"),
            "date_of_birth": _parse_date(r.get("date_of_birth")),
            "account_balance": Decimal(str(r["account_balance"])) if r.get("account_balance") is not None else None,
            "created_at": _parse_timestamp(r.get("created_at")),
        })

    stmt = pg_insert(Customer).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["customer_id"],
        set_={
            "first_name": stmt.excluded.first_name,
            "last_name": stmt.excluded.last_name,
            "email": stmt.excluded.email,
            "phone": stmt.excluded.phone,
            "address": stmt.excluded.address,
            "date_of_birth": stmt.excluded.date_of_birth,
            "account_balance": stmt.excluded.account_balance,
            "created_at": stmt.excluded.created_at,
        },
    )

    db.execute(stmt)
    db.commit()
    logger.info(f"Upserted {len(rows)} records into the database.")
    return len(rows)


def run_ingestion_pipeline(db: Session) -> dict:
    """
    High-level entry point called by the /api/ingest endpoint.
    Returns a summary dict with status and records_processed count.
    """
    try:
        records = fetch_all_customers_from_flask()
        count = upsert_customers(db, records)
        return {"status": "success", "records_processed": count}
    except httpx.HTTPError as exc:
        logger.error(f"HTTP error while fetching from Flask: {exc}")
        raise RuntimeError(f"Failed to reach mock server: {exc}") from exc
    except Exception as exc:
        logger.error(f"Ingestion error: {exc}")
        raise
