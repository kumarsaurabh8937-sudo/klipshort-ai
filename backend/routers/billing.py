"""Public catalog, authenticated checkout and signed Razorpay webhooks."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from middleware.rate_limiter import limiter
from routers.jobs import get_current_user
from services.payment_service import payments, PaymentError

router = APIRouter(prefix="/billing")


class CreateOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pack_id: str = Field(pattern=r"^[a-z0-9_-]{2,40}$")


class VerifyPayment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str = Field(pattern=r"^order_[A-Za-z0-9]{4,80}$")
    payment_id: str = Field(pattern=r"^pay_[A-Za-z0-9]{4,80}$")
    signature: str = Field(pattern=r"^[a-f0-9]{64}$")


def call(function, *args):
    try:
        return function(*args)
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@router.get("/catalog")
@limiter.limit("60/minute")
def catalog(request: Request):
    return payments.catalog()


@router.post("/orders", status_code=201)
@limiter.limit("10/minute")
def create_order(request: Request, body: CreateOrder, user=Depends(get_current_user)):
    return call(payments.create_order, user["uid"], body.pack_id)


@router.post("/verify")
@limiter.limit("20/minute")
def verify_payment(request: Request, body: VerifyPayment, user=Depends(get_current_user)):
    return call(payments.verify, user["uid"], body.order_id, body.payment_id, body.signature)


@router.get("/orders/{order_id}")
@limiter.limit("30/minute")
def check_order(request: Request, order_id: str, user=Depends(get_current_user)):
    return call(payments.check, user["uid"], order_id)


@router.post("/webhook")
async def webhook(request: Request):
    # Stream with a cap; do not buffer unbounded unauthenticated request bodies.
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 256 * 1024:
            raise HTTPException(status_code=413, detail="Webhook payload too large.")
    return await run_in_threadpool(call, payments.webhook, bytes(raw), request.headers.get("X-Razorpay-Signature", ""))
