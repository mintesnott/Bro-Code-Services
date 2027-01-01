import uuid
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import CurrentMiniAppCustomer, DbSession
from app.api.routes import bot as bot_routes
from app.core.config import settings
from app.core.security import create_miniapp_access_token
from app.models import Customer, Product
from app.schemas.miniapp import (
    MiniAppAuthIn,
    MiniAppAuthOut,
    MiniAppCartCheckoutIn,
    MiniAppCartRewardPreviewIn,
    MiniAppCryptoAddressesIn,
    MiniAppOrderCreateIn,
    MiniAppOrderRewardPreviewIn,
    MiniAppPaymentClaimIn,
    MiniAppPhoneUpdateIn,
    MiniAppProfileOut,
    MiniAppReferralInviteIn,
    MiniAppWalletDepositCreateIn,
    MiniAppWalletDepositOut,
)
from app.schemas.order import (
    CartCheckoutIn,
    CartItemAddIn,
    CartItemUpdateIn,
    CartOut,
    CartRewardPreviewIn,
    CustomerCryptoAddressesUpdate,
    CustomerOut,
    OrderCreate,
    OrderCreated,
    OrderOut,
    OrderRewardPreviewIn,
    PaymentClaimIn,
    PaymentClaimResult,
    PaymentPublic,
    ReceivingAccountPublic,
    RewardPreviewOut,
    SavedRecipientCreate,
    SavedRecipientOut,
    SavedRecipientUpdate,
)
from app.schemas.referral import (
    BotReferralCampaignOut,
    BotReferralInviteCreate,
    BotReferralInviteOut,
    BotReferralProgressOut,
)
from app.schemas.rewards import (
    BotCampaignClaimIn,
    BotCampaignClaimOut,
    BotCampaignOut,
    BotLuckyDrawEntryOut,
    BotLuckyDrawOut,
    BotMilestoneProgressOut,
    BotMyRewardOut,
)
from app.schemas.wallet import WalletOut, WalletTransactionOut
from app.services.catalog import category_chain_active
from app.services.customer_registration import register_customer
from app.services.telegram_webapp import validate_telegram_webapp_init_data

router = APIRouter(prefix="/miniapp", tags=["telegram mini app"])


def _telegram_id(customer: Customer) -> int:
    # Mini App customers are created from Telegram's verified initData.
    if customer.telegram_id is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Telegram identity is not linked to this customer account",
        )
    return customer.telegram_id


@router.post("/auth", response_model=MiniAppAuthOut)
async def authenticate_miniapp(payload: MiniAppAuthIn, db: DbSession):
    bot_token = settings.TELEGRAM_BOT_TOKEN.strip()
    if not bot_token:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Telegram Mini App authentication is not configured",
        )

    try:
        identity = validate_telegram_webapp_init_data(
            payload.init_data,
            bot_token,
            settings.MINIAPP_AUTH_MAX_AGE_SECONDS,
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Invalid or expired Telegram session",
        ) from exc

    from app.schemas.order import CustomerUpsert

    customer_payload = CustomerUpsert(**identity)
    customer = await register_customer(customer_payload, db, reject_blocked=True)

    if customer.is_blocked:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Customer account is blocked")

    token = create_miniapp_access_token(str(customer.id))
    return MiniAppAuthOut(
        access_token=token,
        expires_in=settings.MINIAPP_SESSION_EXPIRE_MINUTES * 60,
        customer=customer,
    )


@router.post(
    "/dev-auth",
    response_model=MiniAppAuthOut,
    include_in_schema=False,
)
async def authenticate_miniapp_dev(request: Request, db: DbSession):
    # Browser preview auth is opt-in, debug-only, and restricted to loopback.
    if not settings.DEBUG or not settings.MINIAPP_DEV_AUTH_ENABLED:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")

    client_host = request.client.host if request.client else None
    if client_host not in {"127.0.0.1", "::1", "testclient"}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")

    origin = request.headers.get("origin")
    if origin:
        parsed_origin = urlsplit(origin)
        if (
            parsed_origin.scheme != "http"
            or parsed_origin.hostname not in {"localhost", "127.0.0.1"}
        ):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")

    customer_id = settings.MINIAPP_DEV_AUTH_CUSTOMER_ID
    if customer_id is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Local Mini App preview customer is not configured",
        )

    customer = await db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Preview customer not found")
    if customer.is_blocked:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Customer account is blocked")
    if customer.telegram_id is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Preview customer must have a linked Telegram account",
        )

    token = create_miniapp_access_token(str(customer.id))
    return MiniAppAuthOut(
        access_token=token,
        expires_in=settings.MINIAPP_SESSION_EXPIRE_MINUTES * 60,
        customer=customer,
    )


@router.get("/me", response_model=CustomerOut)
async def get_miniapp_customer(customer: CurrentMiniAppCustomer):
    return customer


# Profile and customer-owned settings


@router.get("/products/{product_id}/prefill")
async def get_product_prefill(
    product_id: uuid.UUID,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    product = await db.scalar(
        select(Product).where(
            Product.id == product_id,
            Product.is_active.is_(True),
        )
    )
    if product is None or not await category_chain_active(db, product.category_id):
        raise HTTPException(404, "Product not found")

    profile_values: dict[str, str] = {}
    if customer.phone and bot_routes.valid_ethiopian_phone(
        customer.phone, "customer_phone"
    ):
        profile_values["phone_number"] = customer.phone
    if customer.telegram_username:
        profile_values["telegram_username"] = customer.telegram_username
    if customer.bep20_address:
        profile_values["bep20_address"] = customer.bep20_address
    if customer.polygon_address:
        profile_values["polygon_address"] = customer.polygon_address

    aliases = {
        "phone_number": {"phone", "phonenumber", "mobile", "mobilenumber"},
        "recipient_phone": {"recipientphone", "recipientphonenumber"},
        "telegram_username": {"telegram", "telegramusername", "telegramuser", "username"},
        "safaricom_phone_number": {
            "safaricom", "safaricomphone", "safaricomphonenumber", "safaricomnumber"
        },
        "bep20_address": {
            "bep20", "bep20address", "bep20walletaddress",
            "bscaddress", "binancesmartchainaddress"
        },
        "polygon_address": {
            "polygon", "polygonaddress", "polygonwalletaddress", "maticaddress"
        },
    }
    result: dict[str, str] = {}
    for field in product.input_fields or []:
        key = str(field.get("key", ""))
        kind = bot_routes.phone_input_kind(key, field.get("type"))
        if kind is None:
            normalized_type = "".join(
                char for char in str(field.get("type", "")).lower() if char.isalnum()
            )
            normalized_key = "".join(
                char for char in key.lower() if char.isalnum()
            )
            if normalized_type == "bep20address":
                kind = "bep20_address"
            elif normalized_type == "polygonaddress":
                kind = "polygon_address"
            else:
                kind = next(
                    (
                        candidate
                        for candidate, names in aliases.items()
                        if normalized_key in names
                    ),
                    None,
                )

        if kind == "recipient_phone":
            kind = "phone_number"
        source_kind = kind
        if (
            kind in {"ethio_telecom_phone_number", "safaricom_phone_number"}
            and kind not in profile_values
        ):
            source_kind = "phone_number"

        value = profile_values.get(source_kind or "")
        if value is None:
            continue
        if (
            kind in {"ethio_telecom_phone_number", "safaricom_phone_number"}
            and not bot_routes.valid_ethiopian_phone(value, kind)
        ):
            continue
        result[key] = value

    return result


@router.get("/profile", response_model=MiniAppProfileOut)
async def get_profile(customer: CurrentMiniAppCustomer, db: DbSession):
    profile = await bot_routes.profile(_telegram_id(customer), db)
    return MiniAppProfileOut(
        full_name=profile.full_name,
        telegram_username=profile.telegram_username,
        phone=profile.phone,
        bep20_address=profile.bep20_address,
        polygon_address=profile.polygon_address,
        member_since=profile.member_since,
        orders_total=profile.orders_total,
        orders_completed=profile.orders_completed,
    )


@router.put("/profile/phone")
async def update_profile_phone(
    payload: MiniAppPhoneUpdateIn,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    phone = payload.phone.strip()
    if not bot_routes.valid_ethiopian_phone(phone, "customer_phone"):
        raise HTTPException(422, "Enter a valid Ethiopian mobile number")
    from app.schemas.order import CustomerUpsert

    updated = await register_customer(
        CustomerUpsert(
            telegram_id=_telegram_id(customer),
            full_name=customer.full_name,
            telegram_username=customer.telegram_username,
            phone=phone,
        ),
        db,
        reject_blocked=True,
    )
    return {"phone": updated.phone}


@router.put("/profile/crypto-addresses")
async def update_crypto_addresses(
    payload: MiniAppCryptoAddressesIn,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    legacy_payload = CustomerCryptoAddressesUpdate(
        telegram_id=_telegram_id(customer),
        **payload.model_dump(exclude_unset=True),
    )
    return await bot_routes.update_profile_crypto_addresses(legacy_payload, db)


# Wallet and public payment instructions


@router.get("/receiving-accounts", response_model=list[ReceivingAccountPublic])
async def get_receiving_accounts(
    _customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.receiving_accounts(db)


@router.get("/wallet", response_model=WalletOut)
async def get_wallet(customer: CurrentMiniAppCustomer, db: DbSession):
    return await bot_routes.my_wallet(_telegram_id(customer), db)


@router.post(
    "/wallet/deposits",
    response_model=MiniAppWalletDepositOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_wallet_deposit(
    payload: MiniAppWalletDepositCreateIn,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    from app.schemas.wallet import WalletDepositCreateIn

    legacy_payload = WalletDepositCreateIn(
        telegram_id=_telegram_id(customer),
        amount=payload.amount,
        method=payload.method,
        reference=payload.reference,
        receiving_account_id=payload.receiving_account_id,
        proof_url=payload.cbe_receipt_url,
    )
    return await bot_routes.create_my_wallet_deposit(legacy_payload, db)


@router.get("/wallet/deposits", response_model=list[MiniAppWalletDepositOut])
async def list_wallet_deposits(
    customer: CurrentMiniAppCustomer,
    db: DbSession,
    limit: int = 10,
):
    return await bot_routes.my_wallet_deposits(_telegram_id(customer), db, limit)


@router.get("/wallet/transactions", response_model=list[WalletTransactionOut])
async def list_wallet_transactions(
    customer: CurrentMiniAppCustomer,
    db: DbSession,
    limit: int = 20,
):
    return await bot_routes.my_wallet_transactions(_telegram_id(customer), db, limit)


# Campaigns, rewards, milestones, lucky draws and referrals


@router.get("/campaigns", response_model=list[BotCampaignOut])
async def list_campaigns(
    _customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.list_discount_campaigns(db)


@router.get("/my-rewards", response_model=list[BotMyRewardOut])
async def list_my_rewards(
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.list_my_rewards(_telegram_id(customer), db)


@router.get("/milestones/progress", response_model=list[BotMilestoneProgressOut])
async def get_milestone_progress(
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.list_milestone_progress(_telegram_id(customer), db)


@router.post("/campaigns/{campaign_id}/claim", response_model=BotCampaignClaimOut)
async def claim_campaign(
    campaign_id: uuid.UUID,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    payload = BotCampaignClaimIn(telegram_id=_telegram_id(customer))
    return await bot_routes.claim_discount_campaign(campaign_id, payload, db)


@router.get("/lucky-draws", response_model=list[BotLuckyDrawOut])
async def list_lucky_draws(
    _customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.list_lucky_draws(db)


@router.post(
    "/lucky-draws/{campaign_id}/enter",
    response_model=BotLuckyDrawEntryOut,
)
async def enter_lucky_draw(
    campaign_id: uuid.UUID,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    payload = BotCampaignClaimIn(telegram_id=_telegram_id(customer))
    return await bot_routes.enter_lucky_draw(campaign_id, payload, db)


@router.get("/referrals/campaigns", response_model=list[BotReferralCampaignOut])
async def list_referral_campaigns(
    _customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.list_referral_campaigns(db)


@router.get("/referrals/progress", response_model=list[BotReferralProgressOut])
async def get_referral_progress(
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.referral_progress(_telegram_id(customer), db)


@router.post("/referrals/invites", response_model=BotReferralInviteOut)
async def create_referral_invite(
    payload: MiniAppReferralInviteIn,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    legacy_payload = BotReferralInviteCreate(
        telegram_id=_telegram_id(customer),
        campaign_id=payload.campaign_id,
    )
    return await bot_routes.create_referral_invite(legacy_payload, db)


# Persistent cart and reward previews


@router.get("/cart", response_model=CartOut)
async def get_cart(customer: CurrentMiniAppCustomer, db: DbSession):
    return await bot_routes.get_cart(_telegram_id(customer), db)


@router.post("/cart/reward-preview", response_model=RewardPreviewOut)
async def preview_cart_reward(
    payload: MiniAppCartRewardPreviewIn,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    legacy_payload = CartRewardPreviewIn(
        telegram_id=_telegram_id(customer),
        reward_code=payload.reward_code,
    )
    return await bot_routes.preview_cart_reward(legacy_payload, db)


@router.post("/orders/reward-preview", response_model=RewardPreviewOut)
async def preview_order_reward(
    payload: MiniAppOrderRewardPreviewIn,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    legacy_payload = OrderRewardPreviewIn(
        telegram_id=_telegram_id(customer),
        items=payload.items,
        reward_code=payload.reward_code,
    )
    return await bot_routes.preview_order_reward(legacy_payload, db)


@router.post("/cart/items", response_model=CartOut, status_code=status.HTTP_201_CREATED)
async def add_cart_item(
    payload: CartItemAddIn,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.add_cart_item(payload, _telegram_id(customer), db)


@router.patch("/cart/items/{item_id}", response_model=CartOut)
async def update_cart_item(
    item_id: uuid.UUID,
    payload: CartItemUpdateIn,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.update_cart_item(
        item_id, payload, _telegram_id(customer), db
    )


@router.delete("/cart/items/{item_id}", response_model=CartOut)
async def remove_cart_item(
    item_id: uuid.UUID,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.remove_cart_item(item_id, _telegram_id(customer), db)


@router.delete("/cart", response_model=CartOut)
async def clear_cart(customer: CurrentMiniAppCustomer, db: DbSession):
    return await bot_routes.clear_cart(_telegram_id(customer), db)


# Saved recipients


@router.get("/saved-recipients", response_model=list[SavedRecipientOut])
async def list_saved_recipients(
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.list_saved_recipients(_telegram_id(customer), db)


@router.post(
    "/saved-recipients",
    response_model=SavedRecipientOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_saved_recipient(
    payload: SavedRecipientCreate,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.create_saved_recipient(
        payload, _telegram_id(customer), db
    )


@router.patch("/saved-recipients/{recipient_id}", response_model=SavedRecipientOut)
async def update_saved_recipient(
    recipient_id: uuid.UUID,
    payload: SavedRecipientUpdate,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.update_saved_recipient(
        recipient_id, payload, _telegram_id(customer), db
    )


@router.delete("/saved-recipients/{recipient_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_saved_recipient(
    recipient_id: uuid.UUID,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    await bot_routes.delete_saved_recipient(
        recipient_id, _telegram_id(customer), db
    )


# Checkout, orders and customer payment actions


@router.post(
    "/orders",
    response_model=OrderCreated,
    status_code=status.HTTP_201_CREATED,
)
async def place_order(
    payload: MiniAppOrderCreateIn,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    legacy_payload = OrderCreate(
        telegram_id=_telegram_id(customer),
        **payload.model_dump(),
    )
    return await bot_routes.place_order(legacy_payload, db)


@router.post(
    "/cart/checkout",
    response_model=OrderCreated,
    status_code=status.HTTP_201_CREATED,
)
async def checkout_cart(
    payload: MiniAppCartCheckoutIn,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    legacy_payload = CartCheckoutIn(
        telegram_id=_telegram_id(customer),
        reward_code=payload.reward_code,
    )
    return await bot_routes.checkout_cart(legacy_payload, db)


@router.get("/orders", response_model=list[OrderOut])
async def list_orders(
    customer: CurrentMiniAppCustomer,
    db: DbSession,
    limit: int = 10,
):
    return await bot_routes.my_orders(_telegram_id(customer), db, limit)


@router.get("/orders/{order_number}", response_model=OrderOut)
async def get_order(
    order_number: str,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.get_order(order_number, _telegram_id(customer), db)


@router.post(
    "/orders/{order_number}/payment",
    response_model=PaymentClaimResult,
    status_code=status.HTTP_201_CREATED,
)
async def submit_order_payment(
    order_number: str,
    payload: MiniAppPaymentClaimIn,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    legacy_payload = PaymentClaimIn(
        telegram_id=_telegram_id(customer),
        method=payload.method,
        reference=payload.reference,
        receiving_account_id=payload.receiving_account_id,
        pasted_text=payload.pasted_text,
    )
    return await bot_routes.submit_payment(order_number, legacy_payload, db)


@router.get("/orders/{order_number}/payment", response_model=PaymentPublic)
async def get_latest_order_payment(
    order_number: str,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.latest_payment(
        order_number, _telegram_id(customer), db
    )


@router.post(
    "/orders/{order_number}/wallet-payment",
    response_model=PaymentClaimResult,
)
async def pay_order_from_wallet(
    order_number: str,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.pay_order_with_wallet(
        order_number, _telegram_id(customer), db
    )


@router.post("/orders/{order_number}/cancel", response_model=OrderOut)
async def cancel_order(
    order_number: str,
    customer: CurrentMiniAppCustomer,
    db: DbSession,
):
    return await bot_routes.cancel_order(
        order_number, _telegram_id(customer), db
    )
