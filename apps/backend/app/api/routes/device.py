from fastapi import APIRouter, Response

from app.api.deps import CurrentDevice, DbSession
from app.schemas.payment import BankTransactionIn, IngestResult
from app.services.payments import ingest_transaction

router = APIRouter(prefix="/device", tags=["device (Android)"])


@router.post("/heartbeat", status_code=204)
async def heartbeat(device: CurrentDevice):
    return Response(status_code=204)  # authenticating already updated last_seen_at


@router.post("/transactions", response_model=IngestResult)
async def ingest(payload: BankTransactionIn, device: CurrentDevice, db: DbSession):
    tx, duplicate = await ingest_transaction(db, device, payload)
    return IngestResult(transaction_id=tx.id, status=tx.status, duplicate=duplicate)