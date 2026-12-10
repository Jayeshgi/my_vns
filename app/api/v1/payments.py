from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.providers import get_payment_provider
from app.providers.base import PaymentProvider
from app.schemas.payment import PaymentLinkCreate, PaymentLinkOut
from app.services import payment as payment_service
from app.services.exceptions import SubscriptionNotFound, SubscriptionNotPayable

router = APIRouter(prefix="/payments", tags=["payments"])


@router.post(
    "/links",
    response_model=PaymentLinkOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_payment_link(
    body: PaymentLinkCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    provider: PaymentProvider = Depends(get_payment_provider),
):
    try:
        payment, plan_id = await payment_service.create_payment_link(
            db,
            body.subscription_id,
            provider,
            user.user_id,
        )
    except SubscriptionNotFound as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "Subscription not found"
        ) from exc
    except SubscriptionNotPayable as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Subscription is not awaiting payment",
        ) from exc

    return PaymentLinkOut(
        payment_id=payment.id,
        subscription_id=payment.subscription_id,
        plan_id=plan_id,
        amount=payment.amount,
        payment_url=payment.payment_url,
        expires_at=payment.expires_at,
    )


@router.get("/success", response_class=HTMLResponse)
async def payment_success() -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><html><head><title>Payment return</title></head>"
        "<body><h1>Payment return</h1><p>Payment confirmation is pending.</p></body></html>"
    )
