import hashlib
import hmac
import json
import secrets
import time
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request, Response
from livekit import api
from pydantic import BaseModel, Field
from redis.exceptions import WatchError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.redis import redis_client
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.vehicle import clean_plate
from app.services.calling import callable_vehicle

router = APIRouter(prefix="/calls", tags=["calls"])
RING_SECONDS = 45
STATE_SECONDS = 7200
ACTIVE_SECONDS = 3600


class StartCall(BaseModel):
    plate_number: str = Field(min_length=4, max_length=24)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def current_status(call: dict) -> str:
    if call["status"] == "RINGING" and time.time() >= call["ring_until"]:
        return "MISSED"
    if call["status"] == "ACCEPTED" and time.time() >= call["active_until"]:
        return "ENDED"
    return call["status"]


def public_state(call_id: str, call: dict) -> dict:
    return {
        "id": call_id,
        "status": current_status(call),
        "plate_number": call["plate"],
    }


async def eligible_vehicle(plate: str, db: AsyncSession) -> Vehicle:
    vehicle = await db.scalar(callable_vehicle(plate))
    if vehicle is None:
        raise HTTPException(404, "Calling is unavailable for this registration.")
    return vehicle


def configured() -> bool:
    return all(
        (settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret)
    )


async def rate_limit(request: Request, operation: str, limit: int) -> None:
    if not configured():
        raise HTTPException(503, "Calling is not configured.")
    ip = request.client.host if request.client else "unknown"
    count = await redis_client.eval(
        "local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],300) end; return n",
        1,
        f"voice:rate:{operation}:" + digest(ip),
    )
    if count > limit:
        raise HTTPException(429, "Too many call requests. Try again in a few minutes.")


@router.get("/lookup/{plate_number}")
async def guest_lookup(
    request: Request,
    plate_number: str = Path(max_length=24),
    db: AsyncSession = Depends(get_db),
):
    await rate_limit(request, "lookup", 30)
    vehicle = await eligible_vehicle(clean_plate(plate_number), db)
    return {
        "plate_number": vehicle.plate_number,
        "brand_name": vehicle.brand_name,
        "model_name": vehicle.model_name,
    }


@router.post("", status_code=201)
async def start_call(
    body: StartCall,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    await rate_limit(request, "start", 10)
    vehicle = await eligible_vehicle(clean_plate(body.plate_number), db)
    call_id, guest_key = uuid4().hex, secrets.token_urlsafe(32)
    lock = "voice:owner:" + str(vehicle.owner_id)
    key = "voice:call:" + call_id
    call = {
        "owner": str(vehicle.owner_id),
        "plate": vehicle.plate_number,
        "guest_hash": digest(guest_key),
        "room": "vns-" + secrets.token_urlsafe(24),
        "status": "RINGING",
        "ring_until": time.time() + RING_SECONDS,
    }
    # Reserve the owner's line and create its call record in one Redis operation.
    created = await redis_client.eval(
        "if redis.call('EXISTS',KEYS[1])==1 then return 0 end "
        "redis.call('SET',KEYS[1],ARGV[1],'EX',ARGV[3]); "
        "redis.call('SET',KEYS[2],ARGV[2],'EX',ARGV[4]); return 1",
        2,
        lock,
        key,
        call_id,
        json.dumps(call),
        RING_SECONDS,
        STATE_SECONDS,
    )
    if not created:
        raise HTTPException(409, "The owner is busy. Try again later.")
    return {**public_state(call_id, call), "guest_key": guest_key}


async def load(call_id: UUID) -> dict:
    raw = await redis_client.get("voice:call:" + call_id.hex)
    if raw is None:
        raise HTTPException(404, "Call expired or unavailable.")
    return json.loads(raw)


async def participant(call, authorization: str, guest_key: str, db: AsyncSession) -> str:
    scheme, _, token = authorization.partition(" ")
    identity = decode_access_token(token) if scheme.lower() == "bearer" and token else None
    if identity and str(identity[0]) == call["owner"]:
        owner = await db.scalar(select(User.user_id).where(
            User.user_id == identity[0], User.session_version == identity[1]
        ))
        if owner is not None:
            return "owner"
    if guest_key and hmac.compare_digest(digest(guest_key), call["guest_hash"]):
        return "guest"
    raise HTTPException(404, "Call expired or unavailable.")


@router.get("/incoming")
async def incoming(user: User = Depends(get_current_user)):
    call_id = await redis_client.get("voice:owner:" + str(user.user_id))
    if call_id:
        call = await load(UUID(call_id))
        if current_status(call) == "RINGING":
            return public_state(call_id, call)
    return None


@router.get("/{call_id}/status")
async def status(
    call_id: UUID, authorization: str = Header(""), x_call_key: str = Header(""),
    db: AsyncSession = Depends(get_db)
):
    call = await load(call_id)
    await participant(call, authorization, x_call_key, db)
    state = public_state(call_id.hex, call)
    return state


@router.post("/{call_id}/{action}")
async def action(
    call_id: UUID,
    action: str,
    response: Response,
    authorization: str = Header(""),
    x_call_key: str = Header(""),
    db: AsyncSession = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    key = "voice:call:" + call_id.hex
    while True:
        try:
            async with redis_client.pipeline(transaction=True) as pipe:
                await pipe.watch(key)
                call = await load(call_id)
                role = await participant(call, authorization, x_call_key, db)
                state = current_status(call)
                if action == "token" and state == "ACCEPTED":
                    vehicle = await eligible_vehicle(call["plate"], db)
                    if (
                        str(vehicle.owner_id) != call["owner"]
                        or current_status(call) != "ACCEPTED"
                    ):
                        raise HTTPException(409, "This call is no longer available.")
                    token = (
                        api.AccessToken(
                            settings.livekit_api_key, settings.livekit_api_secret
                        )
                        .with_identity(role + "-" + call_id.hex)
                        .with_ttl(timedelta(minutes=2))
                        .with_grants(
                            api.VideoGrants(
                                room_join=True,
                                room=call["room"],
                                can_publish=True,
                                can_publish_sources=["microphone"],
                                can_subscribe=True,
                                can_publish_data=False,
                            )
                        )
                        .to_jwt()
                    )
                    pipe.multi()
                    pipe.exists(key)
                    await pipe.execute()
                    return {"url": settings.livekit_url, "token": token}
                lock = "voice:owner:" + call["owner"]
                await pipe.watch(lock)
                reserved = await pipe.get(lock) == call_id.hex
                if (
                    action in {"accept", "reject"}
                    and role == "owner"
                    and state == "RINGING"
                    and reserved
                ):
                    call["status"] = "ACCEPTED" if action == "accept" else "REJECTED"
                    if action == "accept":
                        vehicle = await eligible_vehicle(call["plate"], db)
                        if (
                            str(vehicle.owner_id) != call["owner"]
                            or time.time() >= call["ring_until"]
                        ):
                            raise HTTPException(
                                409, "This call is no longer available."
                            )
                        call["active_until"] = time.time() + ACTIVE_SECONDS
                elif action == "end" and state in {"RINGING", "ACCEPTED"}:
                    call["status"] = "ENDED"
                    call["close_room"] = state == "ACCEPTED"
                elif action == "end" and state == "ENDED":
                    break
                else:
                    raise HTTPException(409, "This action is unavailable for the call.")
                pipe.multi()
                pipe.set(key, json.dumps(call), keepttl=True)
                if reserved:
                    if call["status"] == "ACCEPTED":
                        pipe.expire(lock, ACTIVE_SECONDS)
                    else:
                        pipe.delete(lock)
                await pipe.execute()
                break
        except WatchError:
            continue
    if action == "end" and call.get("close_room"):
        try:
            async with api.LiveKitAPI(
                settings.livekit_url,
                settings.livekit_api_key,
                settings.livekit_api_secret,
            ) as livekit:
                await livekit.room.delete_room(api.DeleteRoomRequest(room=call["room"]))
        except api.TwirpError as exc:
            if exc.code != "not_found":
                raise HTTPException(
                    502, "Call ended. The audio service could not confirm room closure."
                ) from None
    return public_state(call_id.hex, call)
