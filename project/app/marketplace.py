"""Listings for externally issued land credits, separate from department balances."""

import os
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import case, func, or_, select, update
from sqlalchemy.orm import Session, aliased

from app.auth import get_current_session, require_admin
from app.database import LandCreditListing, LandCreditOrder, LandCreditRequest, User, UserSession, get_db

router = APIRouter(prefix="/marketplace", tags=["land credits"])
Quantity = Annotated[int, Field(strict=True, gt=0, le=1_000_000)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class PublishListing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project: Name
    region: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    registry_reference: Name
    quantity: Quantity
    price_paise: int = Field(strict=True, gt=0, le=100_000_000)
    authorized_to_sell: Literal[True]


class ListingView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project: str
    region: str
    registry_reference: str
    quantity: int
    available: int
    price_paise: int
    withdrawn: bool
    created_at: datetime


class RequestCredits(BaseModel):
    quantity: Quantity


class RequestView(BaseModel):
    id: UUID
    listing: ListingView
    quantity: int
    status: Literal["pending", "sold", "declined", "cancelled"]
    contact_name: str
    contact_email: str
    order_status: str | None
    transfer_reference: str | None
    settled: bool
    amount_paise: int | None
    test_payment: bool


class MarketplaceView(BaseModel):
    listings: list[ListingView]
    requests: list[RequestView]
    direct_test_checkout: bool


def direct_test_enabled() -> bool:
    return os.getenv("MARKETPLACE_PAYMENTS_MODE") == "test" and os.getenv("MARKETPLACE_TEST_DIRECT") == "true"


class MarketplaceBalance(BaseModel):
    purchased_credits: int
    awaiting_delivery: int
    test_credits: int


@router.get("/balance", response_model=MarketplaceBalance)
def marketplace_balance(
    buyer: User = Depends(require_admin), db: Session = Depends(get_db),
) -> MarketplaceBalance:
    # Count each purchase once, including legacy sales. The awaiting and test
    # quantities are subsets of the purchased total, not additional credits.
    pending_delivery = LandCreditOrder.status.in_(("paid", "delivered"))
    purchased, awaiting, test_credits = db.execute(select(
        func.coalesce(func.sum(case((or_(LandCreditRequest.status == "sold", pending_delivery), LandCreditRequest.quantity), else_=0)), 0),
        func.coalesce(func.sum(case((pending_delivery, LandCreditRequest.quantity), else_=0)), 0),
        func.coalesce(func.sum(case((LandCreditOrder.status == "test_completed", LandCreditRequest.quantity), else_=0)), 0),
    ).select_from(LandCreditRequest).outerjoin(
        LandCreditOrder, LandCreditOrder.request_id == LandCreditRequest.id,
    ).where(LandCreditRequest.buyer_id == buyer.user_id)).one()
    return MarketplaceBalance(purchased_credits=purchased, awaiting_delivery=awaiting, test_credits=test_credits)


def require_seller(current: tuple[User, UserSession] = Depends(get_current_session)) -> User:
    user, _ = current
    if user.role != "landowner_seller":
        raise HTTPException(403, "Landowner Seller role required")
    return user


@router.get("/", response_model=MarketplaceView)
def marketplace(
    current: tuple[User, UserSession] = Depends(get_current_session), db: Session = Depends(get_db),
) -> MarketplaceView:
    user = current[0]
    contact = aliased(User)
    listings = select(LandCreditListing).order_by(LandCreditListing.created_at.desc(), LandCreditListing.id)
    requests = select(LandCreditRequest, LandCreditListing, contact, LandCreditOrder).join_from(
        LandCreditRequest, LandCreditListing, LandCreditRequest.listing_id == LandCreditListing.id,
    ).outerjoin(LandCreditOrder, LandCreditOrder.request_id == LandCreditRequest.id
    ).order_by(LandCreditRequest.created_at.desc(), LandCreditRequest.id)
    if user.role == "landowner_seller":
        listings = listings.where(LandCreditListing.seller_id == user.user_id)
        requests = requests.join(contact, contact.user_id == LandCreditRequest.buyer_id).where(
            LandCreditListing.seller_id == user.user_id,
        )
    elif user.role == "admin":
        listings = listings.join(User, User.user_id == LandCreditListing.seller_id).where(
            User.is_active.is_(True), LandCreditListing.withdrawn.is_(False), LandCreditListing.available > 0,
        )
        requests = requests.join(contact, contact.user_id == LandCreditListing.seller_id).where(
            LandCreditRequest.buyer_id == user.user_id,
        )
    else:
        raise HTTPException(403, "Marketplace access requires a workspace admin or Landowner Seller account")
    return MarketplaceView(
        direct_test_checkout=direct_test_enabled(),
        listings=[ListingView.model_validate(item) for item in db.scalars(listings)],
        requests=[RequestView(
            id=item.id, listing=ListingView.model_validate(listing), quantity=item.quantity,
            status=item.status, contact_name=person.name, contact_email=person.email,
            order_status=order.status if order else None,
            transfer_reference=order.transfer_reference if order else None,
            settled=bool(order and order.settled), amount_paise=order.amount_paise if order else None,
            test_payment=bool(order and order.transfer_id is None),
        ) for item, listing, person, order in db.execute(requests)],
    )


@router.post("/listings", response_model=ListingView, status_code=201)
def publish_listing(
    payload: PublishListing, seller: User = Depends(require_seller), db: Session = Depends(get_db),
) -> LandCreditListing:
    listing = LandCreditListing(
        seller_id=seller.user_id, available=payload.quantity,
        **payload.model_dump(exclude={"authorized_to_sell"}),
    )
    db.add(listing)
    db.commit()
    db.refresh(listing)
    return listing


def lock_listing(db: Session, listing_id: UUID, seller_id: int | None = None) -> LandCreditListing:
    query = select(LandCreditListing).where(LandCreditListing.id == listing_id)
    if seller_id is not None:
        query = query.where(LandCreditListing.seller_id == seller_id)
    listing = db.scalar(query.with_for_update())
    if listing is None:
        raise HTTPException(404, "Listing not found")
    return listing


@router.post("/listings/{listing_id}/requests", status_code=201)
def request_credits(
    listing_id: UUID, payload: RequestCredits, buyer: User = Depends(require_admin), db: Session = Depends(get_db),
) -> dict[str, UUID]:
    listing = lock_listing(db, listing_id)
    if listing.withdrawn or not db.get(User, listing.seller_id).is_active:
        raise HTTPException(404, "Listing is no longer open")
    if payload.quantity > listing.available:
        raise HTTPException(409, "The requested quantity is no longer available")
    if db.scalar(select(LandCreditRequest.id).where(
        LandCreditRequest.listing_id == listing_id, LandCreditRequest.buyer_id == buyer.user_id,
        LandCreditRequest.status == "pending",
    )) is not None:
        raise HTTPException(409, "You already have a pending request for this listing")
    item = LandCreditRequest(listing_id=listing_id, buyer_id=buyer.user_id, quantity=payload.quantity)
    db.add(item)
    db.commit()
    return {"id": item.id}


def cancel_pending(db: Session, listing_id: UUID, remaining: int) -> None:
    db.execute(update(LandCreditRequest).where(
        LandCreditRequest.listing_id == listing_id, LandCreditRequest.status == "pending",
        LandCreditRequest.quantity > remaining,
        ~LandCreditRequest.id.in_(select(LandCreditOrder.request_id)),
    ).values(status="cancelled"))


@router.post("/listings/{listing_id}/withdraw", status_code=204)
def withdraw_listing(
    listing_id: UUID, seller: User = Depends(require_seller), db: Session = Depends(get_db),
) -> Response:
    listing = lock_listing(db, listing_id, seller.user_id)
    listing.withdrawn = True
    cancel_pending(db, listing_id, 0)
    db.commit()
    return Response(status_code=204)


@router.post("/listings/{listing_id}/requests/{request_id}/{decision}", status_code=204)
def resolve_request(
    listing_id: UUID, request_id: UUID, decision: Literal["sold", "declined"],
    seller: User = Depends(require_seller), db: Session = Depends(get_db),
) -> Response:
    listing = lock_listing(db, listing_id, seller.user_id)
    item = db.get(LandCreditRequest, request_id)
    if item is None or item.listing_id != listing_id:
        raise HTTPException(404, "Purchase request not found")
    if item.status == decision:
        return Response(status_code=204)
    if decision == "sold":
        raise HTTPException(409, "Complete payment and registry delivery through marketplace checkout")
    if listing.withdrawn or item.status != "pending":
        raise HTTPException(409, "This purchase request is no longer open")
    if db.get(LandCreditOrder, request_id) is not None:
        raise HTTPException(409, "This request already has a payment order")
    item.status = decision
    db.commit()
    return Response(status_code=204)
