
import asyncio
import json
import logging
import os

from google.cloud import pubsub_v1


logger = logging.getLogger(__name__)


class PubSubPublisher:

    def __init__(self):
        self.project_id = os.getenv("PUBSUB_PROJECT_ID")
        self.topic_id = "clinical-records"

        if not self.project_id:
            raise RuntimeError("PUBSUB_PROJECT_ID is not configured.")

        self.publisher = pubsub_v1.PublisherClient()

        self.topic_path = self.publisher.topic_path(
            self.project_id,
            self.topic_id,
        )

    async def publish(self, event: dict) -> str:

        message = json.dumps(event).encode("utf-8")

        future = self.publisher.publish(
            self.topic_path,
            message,
            event_type=event["event_type"],
        )

        message_id = await asyncio.to_thread(
            future.result,
            timeout=10,
        )

        logger.info(
            "Pub/Sub event published. message_id=%s",
            message_id,
        )

        return message_id
