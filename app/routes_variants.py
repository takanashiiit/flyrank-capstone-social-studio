from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select
from app.database import get_session
from app.generator import GENERATORS
from app.models import Post, Slot, Variant, utcnow
from app.profiles import validate_variant
router = APIRouter(tags=["variants"])
class VariantCreate(BaseModel):
    post_id: int
    platform: str
    text: str
@router.post("/posts/{post_id}/variants", response_model=list[Variant], status_code=201)
def generate_variants(post_id: int, session: Session = Depends(get_session)):
    post = session.get(Post, post_id)
    if not post:
        raise HTTPException(status_code=404, detail="post not found")
    existing = {
        v.platform
        for v in session.exec(select(Variant).where(Variant.post_id == post_id)).all()
    }
    created = []
    for platform, make in GENERATORS.items():
        if platform in existing:
            continue
        text = make(post)
        errors = validate_variant(platform, text)
        if errors:
            raise HTTPException(status_code=422, detail=errors)
        variant = Variant(post_id=post_id, platform=platform, text=text)
        session.add(variant)
        created.append(variant)
    session.commit()
    for v in created:
        session.refresh(v)
    return created
@router.post("/variants", response_model=Variant, status_code=201)
def create_variant(data: VariantCreate, session: Session = Depends(get_session)):
    if not session.get(Post, data.post_id):
        raise HTTPException(status_code=404, detail="post not found")
    errors = validate_variant(data.platform, data.text)
    if errors:
        raise HTTPException(status_code=422, detail=errors)
    variant = Variant(post_id=data.post_id, platform=data.platform, text=data.text)
    session.add(variant)
    session.commit()
    session.refresh(variant)
    return variant
@router.get("/variants", response_model=list[Variant])
def list_variants(status: Optional[str] = None, session: Session = Depends(get_session)):
    query = select(Variant)
    if status:
        query = query.where(Variant.status == status)
    return session.exec(query).all()
class VariantEdit(BaseModel):
    text: str


def get_variant_or_404(session: Session, variant_id: int) -> Variant:
    variant = session.get(Variant, variant_id)
    if not variant:
        raise HTTPException(status_code=404, detail="variant not found")
    return variant


def change_status(session: Session, variant_id: int, allowed_from: set, new_status: str) -> Variant:
    variant = get_variant_or_404(session, variant_id)
    if variant.status not in allowed_from:
        raise HTTPException(
            status_code=409,
            detail=f"cannot move a variant from '{variant.status}' to '{new_status}'",
        )
    variant.status = new_status
    variant.updated_at = utcnow()
    session.add(variant)
    session.commit()
    session.refresh(variant)
    return variant


@router.post("/variants/{variant_id}/approve", response_model=Variant)
def approve_variant(variant_id: int, session: Session = Depends(get_session)):
    return change_status(session, variant_id, {"draft"}, "approved")


@router.post("/variants/{variant_id}/reject", response_model=Variant)
def reject_variant(variant_id: int, session: Session = Depends(get_session)):
    return change_status(session, variant_id, {"draft"}, "rejected")


@router.patch("/variants/{variant_id}", response_model=Variant)
def edit_variant(variant_id: int, data: VariantEdit, session: Session = Depends(get_session)):
    variant = get_variant_or_404(session, variant_id)
    if variant.status == "published":
        raise HTTPException(status_code=409, detail="published variants cannot be edited")
    errors = validate_variant(variant.platform, data.text)
    if errors:
        raise HTTPException(status_code=422, detail=errors)
    variant.text = data.text
    variant.status = "draft"
    variant.updated_at = utcnow()
    session.add(variant)
    session.commit()
    session.refresh(variant)
    return variant
class ScheduleRequest(BaseModel):
    scheduled_at: datetime


def to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)

@router.post("/variants/{variant_id}/schedule", response_model=Slot)
def schedule_variant(variant_id: int, data: ScheduleRequest, session: Session = Depends(get_session)):
    variant = get_variant_or_404(session, variant_id)
    if variant.status != "approved":
        raise HTTPException(
            status_code=409,
            detail=f"only approved variants can be scheduled (this one is '{variant.status}')",
        )

    when = to_utc(data.scheduled_at)
    key = f"{variant_id}:{when.isoformat()}"

    existing = session.exec(select(Slot).where(Slot.idempotency_key == key)).first()
    if existing:
        return existing

    slot = Slot(variant_id=variant_id, scheduled_at=when, idempotency_key=key)
    session.add(slot)
    session.commit()
    session.refresh(slot)
    return slot