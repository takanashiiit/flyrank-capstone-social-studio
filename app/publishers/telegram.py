import os
import requests
from dotenv import load_dotenv
from sqlmodel import Session, select
from app.database import engine
from app.models import SentMessage
from app.publishers.base import PublishResult, SocialPublisher
load_dotenv()
class TelegramPublisher(SocialPublisher):
    name = "telegram"
    def publish(self, text: str, idempotency_key: str) -> PublishResult:
        with Session(engine) as session:
            already = session.exec(
                select(SentMessage).where(SentMessage.idempotency_key == idempotency_key)
            ).first()
            if already:
                return PublishResult(True, already.external_url)
        token = os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = os.getenv("TELEGRAM_CHAT_ID")
        if not token or not chat_id:
            return PublishResult(False, error="TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is not set")
        try:
            resp = requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat_id, "text": text},
                timeout=10,
            )
            data = resp.json()
        except (requests.RequestException, ValueError) as e:
            return PublishResult(False, error=f"telegram request failed: {type(e).__name__}")
        if not data.get("ok"):
            return PublishResult(False, error=f"telegram rejected the message: {data.get('description')}")
        message = data["result"]
        username = message["chat"].get("username")
        url = f"https://t.me/{username}/{message['message_id']}" if username else f"telegram://{message['message_id']}"
        with Session(engine) as session:
            session.add(SentMessage(platform=self.name, idempotency_key=idempotency_key, external_url=url))
            session.commit()
        return PublishResult(True, url)
