from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional
@dataclass
class PublishResult:
    success: bool
    external_url: Optional[str] = None
    error: Optional[str] = None
class SocialPublisher(ABC):
    """The one interface the app talks to. Every platform implements it."""
    name: str
    @abstractmethod
    def publish(self, text: str, idempotency_key: str) -> PublishResult:
        """Publish text. Calling this again with the same key must not post twice."""
