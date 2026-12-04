import os
import time
from sqlmodel import Session, select
from app.database import engine
from app.models import MockPost
from app.publishers.base import PublishResult, SocialPublisher
class MockPublisher(SocialPublisher):
    """Records what it WOULD post in the database instead of calling a real platform."""
    def publish(self, text: str, idempotency_key: str) -> PublishResult:
        delay = float(os.getenv("MOCK_PUBLISH_DELAY_SECONDS", "0"))
        if delay:
            time.sleep(delay)  # test hook: gives you time to kill the worker mid-publish
        with Session(engine) as session:
            existing = session.exec(
                select(MockPost).where(MockPost.idempotency_key == idempotency_key)
            ).first()
            if existing:
                return PublishResult(True, f"mock://{self.name}/{existing.id}")
            post = MockPost(platform=self.name, text=text, idempotency_key=idempotency_key)
            session.add(post)
            session.commit()
            session.refresh(post)
            return PublishResult(True, f"mock://{self.name}/{post.id}")
class MockXPublisher(MockPublisher):
    name = "mock_x"
class MockLinkedInPublisher(MockPublisher):
    name = "mock_linkedin"
