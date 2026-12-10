"""Run with the scanner Python environment and a disposable REDIS_URL."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
from livekit import api

from app.api.deps import get_current_user
from app.api.v1 import calls
from app.core.security import create_access_token
from app.db.session import get_db
from app.main import app


@unittest.skipUnless(
    os.getenv("VNS_TEST_LIVEKIT") == "1", "Use a disposable Redis instance"
)
class VoiceCallsTests(unittest.IsolatedAsyncioTestCase):
    async def test_foreground_lifecycle_and_token_permissions(self):
        owner = uuid4()
        vehicle = SimpleNamespace(owner_id=owner, plate_number="MH05AB1234")
        settings = SimpleNamespace(
            livekit_url="wss://test.invalid",
            livekit_api_key="test-key",
            livekit_api_secret="test-only-signing-key-for-a-disposable-redis",
        )
        app.dependency_overrides[get_db] = lambda: SimpleNamespace(scalar=AsyncMock(return_value=owner))
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
            user_id=owner
        )
        self.addCleanup(app.dependency_overrides.clear)
        self.addAsyncCleanup(calls.redis_client.aclose)
        owner_auth = {"Authorization": "Bearer " + create_access_token(owner)}
        stranger = {"Authorization": "Bearer " + create_access_token(uuid4())}
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            with (
                patch.object(calls, "settings", settings),
                patch.object(
                    calls, "eligible_vehicle", AsyncMock(return_value=vehicle)
                ),
            ):
                base = "/api/v1/calls"
                first = await client.post(base, json={"plate_number": "MH05AB1234"})
                self.assertEqual(first.status_code, 201)
                invitation = first.json()
                guest = {"X-Call-Key": invitation["guest_key"]}
                call = f"{base}/{invitation['id']}"
                self.assertEqual(
                    (await client.get(f"{base}/incoming", headers=owner_auth)).json()[
                        "id"
                    ],
                    invitation["id"],
                )
                self.assertEqual(
                    (
                        await client.post(base, json={"plate_number": "MH05AB1234"})
                    ).status_code,
                    409,
                )
                self.assertEqual(
                    (await client.post(f"{call}/accept", headers=guest)).status_code,
                    409,
                )
                self.assertEqual(
                    (await client.post(f"{call}/accept", headers=stranger)).status_code,
                    404,
                )
                self.assertEqual(
                    (await client.post(f"{call}/token", headers=guest)).status_code, 409
                )
                self.assertEqual(
                    (await client.post(f"{call}/accept", headers=owner_auth)).json()[
                        "status"
                    ],
                    "ACCEPTED",
                )
                tokens = []
                for headers in (guest, owner_auth):
                    ticket = await client.post(f"{call}/token", headers=headers)
                    self.assertEqual(ticket.status_code, 200)
                    claims = api.TokenVerifier(
                        settings.livekit_api_key, settings.livekit_api_secret
                    ).verify(ticket.json()["token"])
                    self.assertEqual(claims.video.can_publish_sources, ["microphone"])
                    self.assertFalse(claims.video.can_publish_data)
                    tokens.append(claims)
                self.assertNotEqual(tokens[0].identity, tokens[1].identity)
                self.assertEqual(tokens[0].video.room, tokens[1].video.room)
                self.assertEqual(
                    (await client.get(f"{call}/status", headers=stranger)).status_code,
                    404,
                )
                with patch.object(api, "LiveKitAPI") as room_service:
                    room_service.return_value.__aenter__.return_value.room.delete_room = AsyncMock()
                    self.assertEqual(
                        (await client.post(f"{call}/end", headers=guest)).json()[
                            "status"
                        ],
                        "ENDED",
                    )
                self.assertEqual(
                    (
                        await client.post(f"{call}/token", headers=owner_auth)
                    ).status_code,
                    409,
                )
