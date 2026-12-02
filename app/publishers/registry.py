import os
from dotenv import load_dotenv
from app.publishers.base import SocialPublisher
from app.publishers.mock import MockLinkedInPublisher, MockXPublisher
from app.publishers.telegram import TelegramPublisher
load_dotenv()
PUBLISHERS = {
    "telegram": TelegramPublisher,
    "mock_x": MockXPublisher,
    "mock_linkedin": MockLinkedInPublisher,
}
def get_publisher(name: str | None = None) -> SocialPublisher:
    """Return the adapter named in config. The rest of the app never imports a specific adapter."""
    name = name or os.getenv("PUBLISHER", "telegram")
    if name not in PUBLISHERS:
        raise ValueError(f"unknown PUBLISHER '{name}'. Choose one of: {', '.join(PUBLISHERS)}")
    return PUBLISHERS[name]()
