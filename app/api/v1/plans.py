from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.db.session import get_db
from app.models.enums import PlanStatus
from app.schemas.plan import PlanCreate, PlanId, PlanOut, PlanUpdate
from app.services import plan as plan_service
from app.services.exceptions import PlanAlreadyExists, PlanInUse, PlanNotFound

router = APIRouter(prefix="/plans", tags=["plans"])


@router.post(
    "",
    dependencies=[Depends(require_admin)],
    response_model=PlanOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_plan(body: PlanCreate, db: AsyncSession = Depends(get_db)):
    try:
        return await plan_service.create_plan(db, body)
    except PlanAlreadyExists as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A plan with this plan_id or plan_name already exists",
        ) from exc


@router.get("", response_model=list[PlanOut])
async def list_plans(
    status_filter: PlanStatus | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
):
    return (
        []
        if status_filter not in (None, PlanStatus.ACTIVE)
        else await plan_service.list_plans(db, PlanStatus.ACTIVE)
    )


@router.get(
    "/admin/list", dependencies=[Depends(require_admin)], response_model=list[PlanOut]
)
async def admin_plans(db: AsyncSession = Depends(get_db)):
    return await plan_service.list_plans(db)


@router.get("/{plan_id}", response_model=PlanOut)
async def get_plan(plan_id: PlanId, db: AsyncSession = Depends(get_db)):
    try:
        plan = await plan_service.get_plan(db, plan_id)
        if plan.status != PlanStatus.ACTIVE:
            raise PlanNotFound
        return plan
    except PlanNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan not found") from exc


@router.patch(
    "/{plan_id}", dependencies=[Depends(require_admin)], response_model=PlanOut
)
async def update_plan(
    plan_id: PlanId,
    body: PlanUpdate,
    db: AsyncSession = Depends(get_db),
):
    try:
        return await plan_service.update_plan(db, plan_id, body)
    except PlanNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan not found") from exc
    except PlanAlreadyExists as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A plan with this plan_name already exists",
        ) from exc
    except PlanInUse as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Plan has active subscriptions and cannot be edited",
        ) from exc


@router.delete(
    "/{plan_id}",
    dependencies=[Depends(require_admin)],
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_plan(
    plan_id: PlanId,
    db: AsyncSession = Depends(get_db),
) -> Response:
    try:
        await plan_service.delete_plan(db, plan_id)
    except PlanNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan not found") from exc
    except PlanInUse as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Plan has subscriptions and cannot be deleted",
        ) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
