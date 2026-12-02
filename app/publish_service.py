from typing import Optional
from sqlalchemy import update
from sqlmodel import Session, select
from app.database import engine
from app.models import PublishAttempt, Slot, Variant, utcnow
from app.publishers.base import PublishResult
from app.publishers.registry import get_publisher
MAX_ATTEMPTS = 3
def claim_slot(session: Session, slot_id: int) -> bool:
    """Atomically move a slot from pending to publishing. Only one caller can win."""
    result = session.exec(
        update(Slot)
        .where(Slot.id == slot_id, Slot.status == "pending")
        .values(status="publishing")
    )
    session.commit()
    return result.rowcount == 1
def publish_slot(slot_id: int) -> Optional[PublishAttempt]:
    """Publish one slot. Returns the attempt record, or None if the slot was not claimable."""
    with Session(engine) as session:
        if not claim_slot(session, slot_id):
            return None
        slot = session.get(Slot, slot_id)
        variant = session.get(Variant, slot.variant_id)
        if variant is None or variant.status != "approved":
            status = variant.status if variant else "missing"
            attempt = PublishAttempt(
                slot_id=slot.id,
                result="failed",
                error=f"variant is not approved (status: {status}), nothing was published",
            )
            slot.status = "failed"
            session.add(attempt)
            session.add(slot)
            session.commit()
            session.refresh(attempt)
            return attempt
        try:
            result = get_publisher().publish(variant.text, slot.idempotency_key)
        except Exception as e:
            result = PublishResult(False, error=f"adapter crashed: {type(e).__name__}")
        attempt = PublishAttempt(
            slot_id=slot.id,
            result="success" if result.success else "failed",
            external_url=result.external_url,
            error=result.error,
        )
        session.add(attempt)
        if result.success:
            slot.status = "done"
            variant.status = "published"
            variant.updated_at = utcnow()
            session.add(variant)
        else:
            earlier = session.exec(
                select(PublishAttempt).where(
                    PublishAttempt.slot_id == slot.id, PublishAttempt.result == "failed"
                )
            ).all()
            slot.status = "failed" if len(earlier) + 1 >= MAX_ATTEMPTS else "pending"
        session.add(slot)
        session.commit()
        session.refresh(attempt)
        return attempt
def recover_stuck_slots() -> int:
    """Put slots left in 'publishing' (a worker died mid-publish) back to 'pending'."""
    with Session(engine) as session:
        result = session.exec(
            update(Slot).where(Slot.status == "publishing").values(status="pending")
        )
        session.commit()
        return result.rowcount
def run_due_slots() -> int:
    """Publish every pending slot whose time has come. Returns how many were attempted."""
    with Session(engine) as session:
        due_ids = session.exec(
            select(Slot.id)
            .where(Slot.status == "pending", Slot.scheduled_at <= utcnow())
            .order_by(Slot.scheduled_at)
        ).all()
    attempted = 0
    for slot_id in due_ids:
        if publish_slot(slot_id) is not None:
            attempted += 1
    return attempted
