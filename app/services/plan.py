import logging
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import PlanStatus, SubscriptionStatus
from app.models.plan import PlanModel
from app.models.subscription import Subscription
from app.schemas.plan import PlanCreate, PlanUpdate, normalize_plan_id
from app.services.exceptions import PlanAlreadyExists, PlanInUse, PlanNotFound

logger = logging.getLogger(__name__)


async def create_plan(db: AsyncSession, body: PlanCreate) -> PlanModel:
    plan_id = normalize_plan_id(body.plan_id)
    existing = await db.scalar(
        select(PlanModel.plan_id).where(
            or_(PlanModel.plan_id == plan_id, PlanModel.plan_name == body.plan_name)
        )
    )
    if existing is not None:
        logger.warning("Create plan failed: plan ID or name already exists")
        raise PlanAlreadyExists

    plan = PlanModel(
        plan_id=plan_id,
        plan_name=body.plan_name,
        plan_type=body.plan_type,
        price=body.price,
        description=body.description,
        status=body.status,
    )
    db.add(plan)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        logger.warning("Create plan failed: plan ID or name already exists")
        raise PlanAlreadyExists from exc
    await db.refresh(plan)
    return plan


async def list_plans(
    db: AsyncSession,
    status: PlanStatus | None = None,
) -> list[PlanModel]:
    query = select(PlanModel)
    if status is None:
        query = query.where(PlanModel.status != PlanStatus.DELETED)
    else:
        query = query.where(PlanModel.status == status)
    query = query.order_by(PlanModel.created_at.asc())
    result = await db.scalars(query)
    return list(result.all())


async def get_plan(db: AsyncSession, plan_id: str) -> PlanModel:
    normalized_id = normalize_plan_id(plan_id)
    plan = await db.get(PlanModel, normalized_id)
    if plan is None or PlanStatus(plan.status) == PlanStatus.DELETED:
        logger.warning("Get plan failed: plan %s not found", normalized_id)
        raise PlanNotFound
    return plan


async def update_plan(
    db: AsyncSession,
    plan_id: str,
    body: PlanUpdate,
) -> PlanModel:
    normalized_id = normalize_plan_id(plan_id)
    plan = await db.get(PlanModel, normalized_id, with_for_update=True)
    if plan is None or PlanStatus(plan.status) == PlanStatus.DELETED:
        logger.warning("Update plan failed: plan %s not found", normalized_id)
        raise PlanNotFound

    active_subscription = await db.scalar(
        select(Subscription.subscription_id)
        .where(
            Subscription.plan_id == normalized_id,
            Subscription.status == SubscriptionStatus.ACTIVE,
        )
        .limit(1)
    )
    if active_subscription is not None:
        logger.warning(
            "Update plan failed: plan %s has active subscriptions", normalized_id
        )
        raise PlanInUse

    changes = body.model_dump(exclude_unset=True)
    if "plan_name" in changes:
        duplicate_name = await db.scalar(
            select(PlanModel.plan_id).where(
                PlanModel.plan_name == changes["plan_name"],
                PlanModel.plan_id != normalized_id,
            )
        )
        if duplicate_name is not None:
            logger.warning("Update plan failed: plan name already exists")
            raise PlanAlreadyExists

    for field, value in changes.items():
        setattr(plan, field, value)
    plan.updated_at = datetime.now(timezone.utc)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        logger.warning("Update plan failed: plan name already exists")
        raise PlanAlreadyExists from exc
    await db.refresh(plan)
    return plan


async def delete_plan(db: AsyncSession, plan_id: str) -> None:
    normalized_id = normalize_plan_id(plan_id)
    plan = await db.get(PlanModel, normalized_id, with_for_update=True)
    if plan is None or PlanStatus(plan.status) == PlanStatus.DELETED:
        logger.warning("Delete plan failed: plan %s not found", normalized_id)
        raise PlanNotFound

    subscription_id = await db.scalar(
        select(Subscription.subscription_id)
        .where(Subscription.plan_id == normalized_id)
        .limit(1)
    )
    if subscription_id is not None:
        logger.warning("Delete plan failed: plan %s has subscriptions", normalized_id)
        raise PlanInUse

    plan.status = PlanStatus.DELETED
    plan.updated_at = datetime.now(timezone.utc)
    await db.commit()
