from fastapi import APIRouter, Response

from app.api.deps import CurrentDevice, DbSession
from app.schemas.payment import BankTransactionIn, IngestResult, SmsIn, SmsResult
from app.services.payments import ingest_transaction
from app.services.sms_ingest import handle_sms

router = APIRouter(prefix="/device", tags=["device (Android)"])


@router.post("/heartbeat", status_code=204)
async def heartbeat(device: CurrentDevice):
    return Response(status_code=204)  # authenticating already updated last_seen_at


@router.post("/sms", response_model=SmsResult)
async def receive_sms(payload: SmsIn, device: CurrentDevice, db: DbSession):
    """The Android app forwards the raw SMS here; the backend parses it and decides what it is."""
    return await handle_sms(db, device, payload)


@router.post("/transactions", response_model=IngestResult)
async def ingest(payload: BankTransactionIn, device: CurrentDevice, db: DbSession):
    """Structured ingestion (already-parsed data). Kept for tools and tests."""
    tx, duplicate = await ingest_transaction(db, device, payload)
    return IngestResult(transaction_id=tx.id, status=tx.status, duplicate=duplicate)
