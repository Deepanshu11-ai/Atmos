"""Razorpay checkout, held Route settlement, and registry delivery for land credits."""

import hashlib
import hmac
import json
import os
import re
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth import require_admin
from app.credits import PurchaseVerificationRequest, create_razorpay_order, fetch_razorpay_payment, razorpay_credentials, razorpay_request
from app.database import LandCreditOrder, LandCreditRequest, User, get_db
from app.marketplace import cancel_pending, direct_test_enabled, lock_listing, require_seller

router = APIRouter(prefix="/marketplace", tags=["marketplace payments"])


def payment_settings(*, direct_test: bool = False) -> tuple[str, str]:
    mode = os.getenv("MARKETPLACE_PAYMENTS_MODE")
    if mode not in {"test", "live"}:
        raise HTTPException(503, "Marketplace checkout is disabled. Ask your Atmos operator to configure the marketplace payment mode.")
    if direct_test and mode != "test":
        raise HTTPException(409, "This order can only be paid with Razorpay test credentials")
    if not direct_test and not (os.getenv("MARKETPLACE_RAZORPAY_WEBHOOK_SECRET") or "").strip():
        raise HTTPException(503, "Marketplace checkout is disabled. Ask your Atmos operator to configure the Razorpay webhook secret.")
    key_id, key_secret = razorpay_credentials()
    if not key_id.startswith(f"rzp_{mode}_"):
        raise HTTPException(503, "Razorpay credentials do not match marketplace payment mode")
    return key_id, key_secret


def linked_account(seller_id: int) -> str:
    try:
        accounts = json.loads(os.getenv("MARKETPLACE_ROUTE_ACCOUNTS", "{}"))
        account = accounts.get(str(seller_id)) if isinstance(accounts, dict) else None
    except ValueError:
        account = None
    if not isinstance(account, str) or not re.fullmatch(r"acc_[A-Za-z0-9]{1,59}", account):
        raise HTTPException(409, "This seller needs a verified Razorpay Route account before accepting payments")
    return account


def valid_id(value: object, prefix: str) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(rf"{prefix}_[A-Za-z0-9_]{{1,56}}", value))


def locked_order(db: Session, request_id: UUID) -> LandCreditOrder | None:
    return db.scalar(select(LandCreditOrder).where(LandCreditOrder.request_id == request_id)
                     .with_for_update().execution_options(populate_existing=True))


def order_for(db: Session, request_id: UUID, user: User) -> tuple[LandCreditOrder, LandCreditRequest]:
    order = locked_order(db, request_id)
    item = db.get(LandCreditRequest, request_id)
    if order is None or item is None or (
        user.user_id != (order.seller_id if user.role == "landowner_seller" else item.buyer_id)
    ):
        raise HTTPException(404, "Marketplace order not found")
    return order, item


@router.post("/listings/{listing_id}/requests/{request_id}/approve", status_code=204)
def approve(listing_id: UUID, request_id: UUID, seller: User = Depends(require_seller), db: Session = Depends(get_db)) -> Response:
    listing = lock_listing(db, listing_id, seller.user_id)
    item = db.get(LandCreditRequest, request_id)
    if item is None or item.listing_id != listing_id:
        raise HTTPException(404, "Purchase request not found")
    if db.get(LandCreditOrder, request_id) is not None:
        return Response(status_code=204)
    if listing.withdrawn or item.status != "pending" or item.quantity > listing.available:
        raise HTTPException(409, "This request is no longer available for approval")
    direct_test = direct_test_enabled()
    payment_settings(direct_test=direct_test)
    account = None if direct_test else linked_account(seller.user_id)
    amount = item.quantity * listing.price_paise
    if amount < 100:
        raise HTTPException(409, "The minimum checkout total is ₹1.00")
    payload = {
        "receipt": request_id.hex, "amount": amount, "currency": "INR", "partial_payment": False,
    }
    if not direct_test:
        payload["transfers"] = [{"account": account, "amount": amount, "currency": "INR", "on_hold": True}]
    gateway = create_razorpay_order(payload)
    order_id = gateway.get("id")
    if not valid_id(order_id, "order") or gateway.get("amount") != amount or gateway.get("currency") != "INR":
        raise HTTPException(502, "Razorpay did not confirm the expected order amount and currency")
    transfers = gateway.get("transfers")
    transfer_id = None
    if not direct_test:
        transfer = transfers[0] if isinstance(transfers, list) and len(transfers) == 1 else None
        if (not isinstance(transfer, dict) or not valid_id(transfer.get("id"), "trf")
                or transfer.get("recipient") != account or transfer.get("amount") != amount
                or transfer.get("currency") != "INR" or transfer.get("on_hold") is not True):
            raise HTTPException(502, "Razorpay did not confirm the held seller transfer")
        transfer_id = transfer["id"]
    listing.available -= item.quantity
    db.add(LandCreditOrder(request_id=request_id, seller_id=seller.user_id, amount_paise=amount, linked_account=account,
                           razorpay_order_id=order_id, transfer_id=transfer_id))
    db.flush()
    cancel_pending(db, listing.id, listing.available)
    db.commit()
    return Response(status_code=204)


@router.post("/orders/{request_id}/checkout")
def checkout(request_id: UUID, buyer: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    order, item = order_for(db, request_id, buyer)
    key, _ = payment_settings(direct_test=order.transfer_id is None)
    if order.status != "awaiting_payment":
        raise HTTPException(409, "This order is no longer awaiting payment")
    return {"key_id": key, "order_id": order.razorpay_order_id, "amount": order.amount_paise, "currency": "INR", "credits": item.quantity}


def check_payment(order: LandCreditOrder, payment: dict, payment_id: str) -> None:
    if (payment.get("id") != payment_id or payment.get("order_id") != order.razorpay_order_id
            or payment.get("amount") != order.amount_paise or payment.get("currency") != "INR"
            or (order.payment_id is not None and order.payment_id != payment_id)):
        raise HTTPException(409, "Payment does not match this marketplace order")


def apply_payment(db: Session, order: LandCreditOrder, payment: dict, payment_id: str) -> None:
    check_payment(order, payment, payment_id)
    refunded = payment.get("amount_refunded") or 0
    if type(refunded) is not int or not 0 <= refunded <= order.amount_paise:
        raise HTTPException(502, "Invalid refund amount from Razorpay")
    if refunded or payment.get("status") == "refunded":
        order.payment_id = payment_id
        order.refunded_paise = max(order.refunded_paise, refunded)
        order.status = "refunded" if order.refunded_paise == order.amount_paise else "review"
        db.get(LandCreditRequest, order.request_id).status = "cancelled"
    elif payment.get("status") != "captured":
        raise HTTPException(409, "Payment is not yet captured; check the order again before retrying")
    elif order.status == "awaiting_payment":
        order.payment_id = payment_id
        if order.transfer_id is None:
            order.status = "test_completed"
            db.get(LandCreditRequest, order.request_id).status = "sold"
        else:
            order.status = "paid"


@router.post("/orders/{request_id}/verify", status_code=204)
def verify(request_id: UUID, payload: PurchaseVerificationRequest, buyer: User = Depends(require_admin), db: Session = Depends(get_db)) -> Response:
    order, _ = order_for(db, request_id, buyer)
    _, secret = payment_settings(direct_test=order.transfer_id is None)
    if payload.razorpay_order_id != order.razorpay_order_id or not valid_id(payload.razorpay_payment_id, "pay"):
        raise HTTPException(400, "Invalid marketplace checkout references")
    expected = hmac.new(secret.encode(), f"{order.razorpay_order_id}|{payload.razorpay_payment_id}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), payload.razorpay_signature.encode()):
        raise HTTPException(400, "Payment signature is invalid")
    apply_payment(db, order, fetch_razorpay_payment(payload.razorpay_payment_id), payload.razorpay_payment_id)
    db.commit()
    return Response(status_code=204)


@router.post("/orders/{request_id}/sync-payment", status_code=204)
def sync_payment(request_id: UUID, buyer: User = Depends(require_admin), db: Session = Depends(get_db)) -> Response:
    order, _ = order_for(db, request_id, buyer)
    payment_settings(direct_test=order.transfer_id is None)
    if order.status == "awaiting_payment":
        payments = razorpay_request("GET", f"orders/{order.razorpay_order_id}/payments").get("items")
        if not isinstance(payments, list):
            raise HTTPException(502, "Razorpay returned an invalid payment list")
        captured = next((p for p in payments if isinstance(p, dict) and p.get("status") in {"captured", "refunded"}), None)
        if captured is None or not valid_id(captured.get("id"), "pay"):
            raise HTTPException(409, "Razorpay has not reported a captured payment for this order")
        apply_payment(db, order, captured, captured["id"])
        db.commit()
    return Response(status_code=204)


class Delivery(BaseModel):
    reference: str = Field(min_length=1, max_length=160)

    @field_validator("reference", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value


@router.post("/orders/{request_id}/delivery", status_code=204)
def delivery(request_id: UUID, payload: Delivery, seller: User = Depends(require_seller), db: Session = Depends(get_db)) -> Response:
    order, _ = order_for(db, request_id, seller)
    if order.status == "delivered" and order.transfer_reference == payload.reference:
        return Response(status_code=204)
    if order.status != "paid":
        raise HTTPException(409, "Registry transfer can only be recorded after verified payment")
    order.transfer_reference, order.status = payload.reference, "delivered"
    db.commit()
    return Response(status_code=204)


def check_transfer(order: LandCreditOrder, transfer: dict) -> None:
    if (transfer.get("id") != order.transfer_id or transfer.get("recipient") != order.linked_account
            or transfer.get("source") not in {order.razorpay_order_id, order.payment_id}
            or transfer.get("amount") != order.amount_paise or transfer.get("currency") != "INR"):
        raise HTTPException(502, "Razorpay transfer does not match this seller order")


@router.post("/orders/{request_id}/confirm", status_code=204)
def confirm(request_id: UUID, buyer: User = Depends(require_admin), db: Session = Depends(get_db)) -> Response:
    order, item = order_for(db, request_id, buyer)
    if order.status == "completed":
        return Response(status_code=204)
    if order.status != "delivered" or not order.payment_id:
        raise HTTPException(409, "Wait until the seller records the registry transfer")
    payment_settings()
    apply_payment(db, order, fetch_razorpay_payment(order.payment_id), order.payment_id)
    if order.status != "delivered":
        db.commit()
        raise HTTPException(409, "This payment was refunded or needs review")
    transfer = razorpay_request("GET", f"transfers/{order.transfer_id}")
    check_transfer(order, transfer)
    if (transfer.get("transfer_status", transfer.get("status")) != "processed"
            or transfer.get("amount_reversed", 0) != 0):
        raise HTTPException(409, "Seller transfer is not ready for release. Try again or contact support.")
    if transfer.get("on_hold") is not False:
        transfer = razorpay_request("PATCH", f"transfers/{order.transfer_id}", {"on_hold": False})
        check_transfer(order, transfer)
        if (transfer.get("on_hold") is not False or transfer.get("amount_reversed", 0) != 0
                or transfer.get("transfer_status", transfer.get("status")) != "processed"):
            raise HTTPException(502, "Razorpay did not confirm settlement release; retry confirmation")
    order.status, item.status = "completed", "sold"
    order.settled = transfer.get("settlement_status") == "settled"
    db.commit()
    return Response(status_code=204)


@router.get("/seller-wallet")
def wallet(seller: User = Depends(require_seller), db: Session = Depends(get_db)) -> dict[str, int]:
    amounts = {"held_paise": 0, "pending_settlement_paise": 0, "settled_paise": 0, "test_paise": 0}
    for order in db.scalars(select(LandCreditOrder).where(LandCreditOrder.seller_id == seller.user_id,
                                                         LandCreditOrder.status.in_(("paid", "delivered", "completed", "test_completed")))):
        if order.status == "test_completed":
            amounts["test_paise"] += order.amount_paise
            continue
        bucket = "held_paise" if order.status != "completed" else ("settled_paise" if order.settled else "pending_settlement_paise")
        amounts[bucket] += order.amount_paise
    return amounts


@router.post("/orders/{request_id}/sync-settlement", status_code=204)
def sync_settlement(request_id: UUID, seller: User = Depends(require_seller), db: Session = Depends(get_db)) -> Response:
    order, _ = order_for(db, request_id, seller)
    if order.status != "completed":
        raise HTTPException(409, "Settlement is released only after the buyer confirms delivery")
    payment_settings()
    transfer = razorpay_request("GET", f"transfers/{order.transfer_id}")
    check_transfer(order, transfer)
    order.settled = transfer.get("settlement_status") == "settled" and transfer.get("amount_reversed", 0) == 0
    db.commit()
    return Response(status_code=204)


def handle_webhook(event: dict, db: Session) -> None:
    kind = event.get("event")
    if kind not in {"payment.captured", "refund.processed", "payment.dispute.created"}:
        return
    payment_settings()
    payload = event.get("payload", {})
    if kind == "payment.captured":
        entity = (payload.get("payment") or {}).get("entity", {})
        if not valid_id(entity.get("order_id"), "order") or not valid_id(entity.get("id"), "pay"):
            return
        payment_id, order_id = entity["id"], entity["order_id"]
        order = db.scalar(select(LandCreditOrder).where(LandCreditOrder.razorpay_order_id == order_id).with_for_update())
        if order is None:
            return
        payment = fetch_razorpay_payment(payment_id)
    else:
        entity = (payload.get("refund" if kind == "refund.processed" else "dispute") or {}).get("entity", {})
        payment_id = entity.get("payment_id")
        if not valid_id(payment_id, "pay"):
            return
        payment = fetch_razorpay_payment(payment_id)
        order = db.scalar(select(LandCreditOrder).where(LandCreditOrder.razorpay_order_id == payment.get("order_id")).with_for_update())
        if order is None:
            return
    if order.transfer_id is None and os.getenv("MARKETPLACE_PAYMENTS_MODE") != "test":
        return
    apply_payment(db, order, payment, payment_id)
    if kind == "refund.processed" and order.status not in {"refunded", "review"}:
        raise HTTPException(409, "Refund has not propagated; retry webhook")
    if kind == "payment.dispute.created" and order.status != "refunded":
        order.status = "review"
        db.get(LandCreditRequest, order.request_id).status = "cancelled"
    db.commit()


@router.post("/webhooks/razorpay", status_code=204)
async def webhook(request: Request, x_razorpay_signature: str = Header(default=""), db: Session = Depends(get_db)) -> Response:
    secret = os.getenv("MARKETPLACE_RAZORPAY_WEBHOOK_SECRET")
    if not secret or not secret.strip():
        raise HTTPException(503, "Marketplace webhook is not configured")
    raw = await request.body()
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), x_razorpay_signature.encode()):
        raise HTTPException(400, "Webhook signature is invalid")
    try:
        event = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "Invalid webhook JSON") from None
    if not isinstance(event, dict):
        raise HTTPException(400, "Invalid webhook payload")

    await run_in_threadpool(handle_webhook, event, db)
    return Response(status_code=204)
