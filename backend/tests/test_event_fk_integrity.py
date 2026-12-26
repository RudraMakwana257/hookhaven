from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import User
from app.services.events import ingest_event

from .fakes import FakeQueue


async def test_ingestion_respects_foreign_keys(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_maker: async_sessionmaker[AsyncSession],
    queue: FakeQueue,
) -> None:
    endpoint = await client.post(
        "/v1/endpoints", json={"url": "https://hooks.example.com/in"}, headers=auth_headers
    )
    assert endpoint.status_code == 201

    async with session_maker() as session:
        # The default SQLite fixture leaves FK enforcement off. Turn it on for this
        # dedicated regression, matching the production PostgreSQL constraint.
        await session.execute(text("PRAGMA foreign_keys=ON"))
        assert await session.scalar(text("PRAGMA foreign_keys")) == 1
        user = await session.scalar(select(User).where(User.email == "owner@example.com"))
        assert user is not None
        result = await ingest_event(
            session,
            queue,
            user,
            event_type="order.created",
            payload={"order_id": 42},
            idempotency_key="foreign-key-test",
            max_payload_bytes=1024,
        )
        assert len(result.deliveries) == 1
        assert result.deliveries[0].event_id == result.event.id
        assert queue.enqueued == [result.deliveries[0].id]
