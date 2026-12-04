"""Authenticated promo code redemption."""

from fastapi import APIRouter, Depends, HTTPException, Request

from middleware.rate_limiter import limiter
from models.schemas import CodeInput, CreditBalance
from routers.jobs import get_current_user
from services.credit_service import credits
from services.promo_service import ManagementError, promos

router = APIRouter()


@router.post("/credits/redeem", response_model=CreditBalance)
@limiter.limit("10/minute")
async def redeem_code(request: Request, payload: CodeInput, current_user: dict = Depends(get_current_user)):
    uid = current_user["uid"]
    credits.initialize_user(uid, current_user.get("email"), current_user.get("name"))
    try:
        return promos.redeem(uid, payload.code)
    except ManagementError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
