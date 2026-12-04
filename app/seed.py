from sqlmodel import Session, select
from app.database import create_db_and_tables, engine
from app.generator import GENERATORS
from app.models import Post, Variant
from app.profiles import validate_variant
SAMPLE_TITLE = "Why idempotency matters in publishing systems"
SAMPLE_BODY = (
    "Retries are a fact of life in distributed systems. A network call can time out "
    "even when the server did the work.\n\n"
    "A publishing system that retries without care will post the same message twice, "
    "and that costs trust. The fix is an idempotency key: a unique value for each "
    "action, so that repeating the action has the effect of doing it once.\n\n"
    "Pair the key with a database constraint, and even a crashed worker cannot "
    "create a duplicate."
)
def seed():
    create_db_and_tables()
    with Session(engine) as session:
        post = session.exec(select(Post).where(Post.title == SAMPLE_TITLE)).first()
        if post is None:
            post = Post(title=SAMPLE_TITLE, body_markdown=SAMPLE_BODY)
            session.add(post)
            session.commit()
            session.refresh(post)
            print(f"created sample post (id {post.id})")
        else:
            print(f"sample post already exists (id {post.id})")
        existing = {
            v.platform
            for v in session.exec(select(Variant).where(Variant.post_id == post.id)).all()
        }
        for platform, make in GENERATORS.items():
            if platform in existing:
                continue
            text = make(post)
            errors = validate_variant(platform, text)
            if errors:
                raise SystemExit(f"seed variant for {platform} broke a rule: {errors}")
            session.add(Variant(post_id=post.id, platform=platform, text=text))
            print(f"created draft variant for {platform}")
        session.commit()
if __name__ == "__main__":
    seed()
