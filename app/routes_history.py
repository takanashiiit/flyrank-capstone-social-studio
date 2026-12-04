from fastapi import APIRouter, Depends
from sqlmodel import Session, select
from app.database import get_session
from app.models import PublishAttempt, Slot, Variant
router = APIRouter(tags=["history"])
@router.get("/history")
def publish_history(slot_id: int | None = None, session: Session = Depends(get_session)):
    query = (
        select(PublishAttempt, Slot, Variant)
        .join(Slot, PublishAttempt.slot_id == Slot.id)
        .join(Variant, Slot.variant_id == Variant.id)
        .order_by(PublishAttempt.attempted_at.desc())
    )
    if slot_id is not None:
        query = query.where(PublishAttempt.slot_id == slot_id)
    rows = session.exec(query).all()
    return [
        {
            "attempt_id": attempt.id,
            "slot_id": slot.id,
            "variant_id": variant.id,
            "variant_platform": variant.platform,
            "scheduled_at": slot.scheduled_at,
            "slot_status": slot.status,
            "result": attempt.result,
            "external_url": attempt.external_url,
            "error": attempt.error,
            "attempted_at": attempt.attempted_at,
        }
        for attempt, slot, variant in rows
    ]
