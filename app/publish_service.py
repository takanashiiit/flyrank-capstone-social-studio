from typing import Optional
from sqlmodel import Session
from app.database import engine
from app.models import PublishAttempt, Slot, Variant, utcnow
from app.publishers.registry import get_publisher
def publish_slot(slot_id: int) -> Optional[PublishAttempt]:
    """Publish one slot. Returns the attempt record, or None if the slot was already done."""
    with Session(engine) as session:
        slot = session.get(Slot, slot_id)
        if slot is None:
            raise ValueError(f"slot {slot_id} not found")
        if slot.status == "done":
            return None
        variant = session.get(Variant, slot.variant_id)
        if variant is None or variant.status != "approved":
            status = variant.status if variant else "missing"
            attempt = PublishAttempt(
                slot_id=slot.id,
                result="failed",
                error=f"variant is not approved (status: {status}), nothing was published",
            )
            session.add(attempt)
            session.commit()
            session.refresh(attempt)
            return attempt
        result = get_publisher().publish(variant.text, slot.idempotency_key)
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
            session.add(slot)
            session.add(variant)
        session.commit()
        session.refresh(attempt)
        return attempt
