"""Message transport: RabbitMQ for local development, Azure Service Bus on Azure.

A handler receives (body, delivery_count) and answers "ack", "retry" or "dead".
"""
import asyncio
from collections.abc import Awaitable, Callable

from .catalogue import TOPICS, subscribers
from .config import get_settings

Handler = Callable[[bytes, int], Awaitable[str]]


class RabbitTransport:
    def __init__(self, url: str):
        self.url, self.connection, self.channel, self.exchanges = url, None, None, {}
        self._lock = asyncio.Lock()

    async def _connect(self):
        import aio_pika

        async with self._lock:
            if self.connection is None:
                self.connection = await aio_pika.connect_robust(self.url)
                self.channel = await self.connection.channel(publisher_confirms=True)
                await self.channel.set_qos(prefetch_count=10)
                # Every queue is declared up front so events are kept for services that are down.
                for topic in TOPICS:
                    self.exchanges[topic] = await self.channel.declare_exchange(
                        topic, aio_pika.ExchangeType.FANOUT, durable=True)
                    for sub in subscribers(topic):
                        dead = await self.channel.declare_queue(f"{topic}.{sub}.dlq", durable=True)
                        queue = await self.channel.declare_queue(f"{topic}.{sub}", durable=True, arguments={
                            "x-queue-type": "quorum", "x-dead-letter-exchange": "",
                            "x-dead-letter-routing-key": dead.name,
                            "x-delivery-limit": get_settings().max_delivery_count})
                        await queue.bind(self.exchanges[topic])

    async def publish(self, topic: str, body: bytes, message_id: str, event_type: str) -> None:
        import aio_pika

        await self._connect()
        await self.exchanges[topic].publish(aio_pika.Message(
            body, message_id=message_id, type=event_type, content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT), routing_key="", timeout=5)

    async def consume(self, topic: str, subscription: str, handler: Handler) -> None:
        await self._connect()
        queue = await self.channel.get_queue(f"{topic}.{subscription}")

        async def on_message(message):
            count = int((message.headers or {}).get("x-delivery-count", 0)) + 1
            outcome = await handler(message.body, count)
            if outcome == "ack":
                await message.ack()
            else:
                await message.reject(requeue=outcome == "retry")

        await queue.consume(on_message)
        await asyncio.Future()

    async def check(self) -> None:
        await asyncio.wait_for(self._connect(), 3)
        if self.connection.is_closed or not self.connection.connected.is_set():
            raise ConnectionError("broker not connected")

    async def close(self) -> None:
        if self.connection:
            await self.connection.close()


class ServiceBusTransport:
    def __init__(self, namespace: str):
        from azure.identity.aio import DefaultAzureCredential
        from azure.servicebus.aio import ServiceBusClient

        self.credential = DefaultAzureCredential()
        self.client = ServiceBusClient(namespace, self.credential)
        self.senders = {}

    async def publish(self, topic: str, body: bytes, message_id: str, event_type: str) -> None:
        from azure.servicebus import ServiceBusMessage

        if topic not in self.senders:
            self.senders[topic] = self.client.get_topic_sender(topic)
        await self.senders[topic].send_messages(ServiceBusMessage(
            body, message_id=message_id, content_type="application/json",
            application_properties={"event_type": event_type}))

    async def consume(self, topic: str, subscription: str, handler: Handler) -> None:
        from azure.servicebus.aio import AutoLockRenewer

        async with AutoLockRenewer() as renewer, self.client.get_subscription_receiver(
                topic, subscription, prefetch_count=0) as receiver:
            while True:
                batch = await receiver.receive_messages(max_message_count=10, max_wait_time=20)
                for message in batch:
                    renewer.register(receiver, message, max_lock_renewal_duration=120)

                async def settle(message):
                    outcome = await handler(b"".join(message.body), (message.delivery_count or 0) + 1)
                    if outcome == "ack":
                        await receiver.complete_message(message)
                    elif outcome == "retry":
                        await receiver.abandon_message(message)
                    else:
                        await receiver.dead_letter_message(message, reason="EVENT_DEAD_LETTER")

                await asyncio.gather(*(settle(m) for m in batch))

    async def check(self) -> None:
        await asyncio.wait_for(self.credential.get_token("https://servicebus.azure.net/.default"), 5)

    async def close(self) -> None:
        for sender in self.senders.values():
            await sender.close()
        await self.client.close()
        await self.credential.close()


def make_transport():
    s = get_settings()
    if s.servicebus_namespace:
        return ServiceBusTransport(s.servicebus_namespace)
    return RabbitTransport(s.broker_url) if s.broker_url else None
