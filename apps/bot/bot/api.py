"""Thin client for the backend. The bot never touches the database: it only calls this API."""
from __future__ import annotations

from typing import Any

import httpx


class BackendError(Exception):
    """status 0 means the backend could not be reached at all."""

    def __init__(self, status: int, code: str | None, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _parse_error(response: httpx.Response) -> tuple[str | None, str]:
    try:
        body = response.json()
    except ValueError:
        return None, response.text[:200]
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, dict):
        return detail.get("code"), str(detail.get("message") or detail)
    if isinstance(detail, str):
        return None, detail
    if isinstance(detail, list):
        return None, "; ".join(str(d.get("msg", d)) for d in detail if isinstance(d, dict))
    return None, response.text[:200]


class Backend:
    def __init__(self, base_url: str, bot_key: str):
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers={"X-Bot-Key": bot_key}, timeout=15.0
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = await self._client.request(method, f"/api/v1{path}", **kwargs)
        except httpx.HTTPError as exc:
            raise BackendError(0, "unreachable", f"{type(exc).__name__}") from exc
        if response.status_code >= 400:
            code, message = _parse_error(response)
            raise BackendError(response.status_code, code, message)
        return response.json() if response.content else None

    # ---- catalog (public)
    async def categories(self) -> list[dict]:
        return await self._request("GET", "/catalog/categories")

    async def category(self, category_id: str) -> dict:
        return await self._request("GET", f"/catalog/category-by-id/{category_id}")

    async def product(self, product_id: str) -> dict:
        return await self._request("GET", f"/catalog/products/{product_id}")

    async def notification_recipients(self) -> list[int]:
        return await self._request("GET", "/bot/customers/notification-recipients")

    # ---- shop information
    async def info(self) -> dict:
        return await self._request("GET", "/bot/info")

    async def receiving_accounts(self) -> list[dict]:
        return await self._request("GET", "/bot/receiving-accounts")

    # ---- customer wallet
    async def wallet(self, telegram_id: int) -> dict:
        return await self._request(
            "GET",
            "/bot/wallet",
            params={"telegram_id": telegram_id},
        )

    async def create_wallet_deposit(self, payload: dict) -> dict:
        return await self._request(
            "POST",
            "/bot/wallet/deposits",
            json=payload,
        )

    async def wallet_deposits(
        self, telegram_id: int, limit: int = 10
    ) -> list[dict]:
        return await self._request(
            "GET",
            "/bot/wallet/deposits",
            params={"telegram_id": telegram_id, "limit": limit},
        )

    async def wallet_transactions(
        self, telegram_id: int, limit: int = 20
    ) -> list[dict]:
        return await self._request(
            "GET",
            "/bot/wallet/transactions",
            params={"telegram_id": telegram_id, "limit": limit},
        )

    async def pay_order_with_wallet(
        self, order_number: str, telegram_id: int
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/orders/{order_number}/wallet-payment",
            params={"telegram_id": telegram_id},
        )

    # ---- customers and orders
    async def upsert_customer(
        self,
        telegram_id: int,
        full_name: str,
        username: str | None,
        referral_code: str | None = None,
        phone: str | None = None,
    ) -> dict:
        payload = {
            "telegram_id": telegram_id,
            "full_name": full_name[:150],
            "telegram_username": username,
        }
        if referral_code:
            payload["referral_code"] = referral_code
        if phone:
            payload["phone"] = phone

        return await self._request(
            "PUT", "/bot/customers", json=payload
        )

    # ---- referral program
    async def referral_campaigns(self) -> list[dict]:
        return await self._request("GET", "/bot/referrals/campaigns")

    async def referral_progress(self, telegram_id: int) -> list[dict]:
        return await self._request(
            "GET",
            "/bot/referrals/progress",
            params={"telegram_id": telegram_id},
        )

    async def create_referral_invite(
        self, telegram_id: int, campaign_id: str
    ) -> dict:
        return await self._request(
            "POST",
            "/bot/referrals/invites",
            json={
                "telegram_id": telegram_id,
                "campaign_id": campaign_id,
            },
        )

    # ---- customer discount campaigns
    async def campaigns(self) -> list[dict]:
        return await self._request("GET", "/bot/campaigns")

    async def milestone_progress(self, telegram_id: int) -> list[dict]:
        return await self._request(
            "GET",
            "/bot/milestones/progress",
            params={"telegram_id": telegram_id},
        )

    async def my_rewards(self, telegram_id: int) -> list[dict]:
        return await self._request(
            "GET",
            "/bot/my-rewards",
            params={"telegram_id": telegram_id},
        )

    async def claim_campaign(self, campaign_id: str, telegram_id: int) -> dict:
        return await self._request(
            "POST",
            f"/bot/campaigns/{campaign_id}/claim",
            json={"telegram_id": telegram_id},
        )

    async def create_order(
        self,
        telegram_id: int,
        product_id: str,
        answers: dict[str, str],
        *,
        is_gift: bool = False,
        recipient_data: dict[str, str] | None = None,
        saved_recipient_id: str | None = None,
        reward_code: str | None = None,
        face_value: int | None = None,
        usdt_amount: str | None = None,
    ) -> dict:
        item = {
            "product_id": product_id,
            "quantity": 1,
            "customer_input": answers,
            "is_gift": is_gift,
        }
        if recipient_data is not None:
            item["recipient_data"] = recipient_data
        if saved_recipient_id is not None:
            item["saved_recipient_id"] = saved_recipient_id
        if face_value is not None:
            item["face_value"] = face_value
        if usdt_amount is not None:
            item["usdt_amount"] = usdt_amount

        payload = {"telegram_id": telegram_id, "items": [item]}
        if reward_code is not None:
            payload["reward_code"] = reward_code
        return await self._request("POST", "/bot/orders", json=payload)

    async def preview_order_reward(
        self,
        telegram_id: int,
        items: list[dict],
        reward_code: str,
    ) -> dict:
        return await self._request(
            "POST",
            "/bot/orders/reward-preview",
            json={
                "telegram_id": telegram_id,
                "items": items,
                "reward_code": reward_code,
            },
        )

    # ---- customer cart
    async def cart(self, telegram_id: int) -> dict:
        return await self._request(
            "GET", "/bot/cart", params={"telegram_id": telegram_id}
        )

    async def add_cart_item(
        self,
        telegram_id: int,
        product_id: str,
        quantity: int = 1,
        customer_input: dict[str, str] | None = None,
        is_gift: bool = False,
        recipient_data: dict[str, str] | None = None,
        saved_recipient_id: str | None = None,
        face_value: int | None = None,
        usdt_amount: str | None = None,
    ) -> dict:
        payload = {
            "product_id": product_id,
            "quantity": quantity,
            "customer_input": customer_input or {},
            "is_gift": is_gift,
        }
        if recipient_data is not None:
            payload["recipient_data"] = recipient_data
        if saved_recipient_id is not None:
            payload["saved_recipient_id"] = saved_recipient_id
        if face_value is not None:
            payload["face_value"] = face_value
        if usdt_amount is not None:
            payload["usdt_amount"] = usdt_amount
        return await self._request(
            "POST",
            "/bot/cart/items",
            params={"telegram_id": telegram_id},
            json=payload,
        )

    async def update_cart_item(
        self,
        telegram_id: int,
        item_id: str,
        quantity: int | None = None,
        customer_input: dict[str, str] | None = None,
        is_gift: bool | None = None,
        recipient_data: dict[str, str] | None = None,
        saved_recipient_id: str | None = None,
        face_value: int | None = None,
        usdt_amount: str | None = None,
    ) -> dict:
        payload = {}
        if quantity is not None:
            payload["quantity"] = quantity
        if customer_input is not None:
            payload["customer_input"] = customer_input
        if is_gift is not None:
            payload["is_gift"] = is_gift
        if recipient_data is not None:
            payload["recipient_data"] = recipient_data
        if saved_recipient_id is not None:
            payload["saved_recipient_id"] = saved_recipient_id
        if face_value is not None:
            payload["face_value"] = face_value
        if usdt_amount is not None:
            payload["usdt_amount"] = usdt_amount
        return await self._request(
            "PATCH",
            f"/bot/cart/items/{item_id}",
            params={"telegram_id": telegram_id},
            json=payload,
        )

    async def remove_cart_item(self, telegram_id: int, item_id: str) -> dict:
        return await self._request(
            "DELETE",
            f"/bot/cart/items/{item_id}",
            params={"telegram_id": telegram_id},
        )

    async def preview_cart_reward(
        self, telegram_id: int, reward_code: str
    ) -> dict:
        return await self._request(
            "POST",
            "/bot/cart/reward-preview",
            json={"telegram_id": telegram_id, "reward_code": reward_code},
        )

    async def checkout_cart(
        self, telegram_id: int, reward_code: str | None = None
    ) -> dict:
        payload = {"telegram_id": telegram_id}
        if reward_code is not None:
            payload["reward_code"] = reward_code
        return await self._request("POST", "/bot/cart/checkout", json=payload)

    # ---- saved recipients
    async def saved_recipients(self, telegram_id: int) -> list[dict]:
        return await self._request(
            "GET",
            "/bot/saved-recipients",
            params={"telegram_id": telegram_id},
        )

    async def create_saved_recipient(
        self,
        telegram_id: int,
        label: str,
        recipient_data: dict[str, str],
    ) -> dict:
        return await self._request(
            "POST",
            "/bot/saved-recipients",
            params={"telegram_id": telegram_id},
            json={"label": label, "recipient_data": recipient_data},
        )

    async def update_saved_recipient(
        self,
        telegram_id: int,
        recipient_id: str,
        *,
        label: str | None = None,
        recipient_data: dict[str, str] | None = None,
    ) -> dict:
        payload = {}
        if label is not None:
            payload["label"] = label
        if recipient_data is not None:
            payload["recipient_data"] = recipient_data
        if not payload:
            raise ValueError("Provide a label or recipient_data to update")
        return await self._request(
            "PATCH",
            f"/bot/saved-recipients/{recipient_id}",
            params={"telegram_id": telegram_id},
            json=payload,
        )

    async def delete_saved_recipient(
        self, telegram_id: int, recipient_id: str
    ) -> None:
        await self._request(
            "DELETE",
            f"/bot/saved-recipients/{recipient_id}",
            params={"telegram_id": telegram_id},
        )

    async def order(self, order_number: str, telegram_id: int) -> dict:
        return await self._request("GET", f"/bot/orders/{order_number}", params={"telegram_id": telegram_id})

    async def latest_payment(self, order_number: str, telegram_id: int) -> dict:
        return await self._request(
            "GET",
            f"/bot/orders/{order_number}/payment",
            params={"telegram_id": telegram_id},
        )

    async def my_orders(self, telegram_id: int) -> list[dict]:
        return await self._request("GET", "/bot/orders", params={"telegram_id": telegram_id})

    async def cancel_order(self, order_number: str, telegram_id: int) -> dict:
        return await self._request(
            "POST", f"/bot/orders/{order_number}/cancel", params={"telegram_id": telegram_id}
        )

    async def submit_claim(self, order_number: str, body: dict) -> dict:
        return await self._request("POST", f"/bot/orders/{order_number}/payment", json=body)

    async def active_orders(self) -> list[dict]:
        return await self._request("GET", "/bot/active-orders")

    # ---- profile and admin actions
    async def profile(self, telegram_id: int) -> dict:
        return await self._request("GET", "/bot/profile", params={"telegram_id": telegram_id})

    async def update_crypto_addresses(self, telegram_id: int, **addresses) -> dict:
        return await self._request(
            "PUT", "/bot/profile/crypto-addresses",
            json={"telegram_id": telegram_id, **addresses},
        )

    async def admin_link(self, code: str, telegram_id: int) -> dict:
        return await self._request(
            "POST",
            "/bot/admin/link",
            json={"code": code, "telegram_id": telegram_id},
        )

    async def admin_todo(self, admin_telegram_id: int) -> list[dict]:
        return await self._request(
            "GET",
            "/bot/admin/todo",
            params={"admin_telegram_id": admin_telegram_id},
        )

    async def admin_order(self, order_number: str, admin_telegram_id: int) -> dict:
        return await self._request(
            "GET",
            f"/bot/admin/orders/{order_number}",
            params={"admin_telegram_id": admin_telegram_id},
        )

    async def admin_set_status(
        self, order_number: str, status: str, admin_telegram_id: int
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/admin/orders/{order_number}/status",
            params={"admin_telegram_id": admin_telegram_id},
            json={"status": status},
        )

    # ---- durable admin notification outbox
    async def claim_admin_outbox(self, limit: int = 20) -> list[dict]:
        return await self._request(
            "POST", "/bot/admin/outbox/claim", params={"limit": limit}
        )

    async def acknowledge_admin_outbox_sent(
        self, outbox_id: str, lease_token: str
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/admin/outbox/{outbox_id}/sent",
            json={"lease_token": lease_token},
        )

    async def fail_admin_outbox(
        self, outbox_id: str, lease_token: str, error: str
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/admin/outbox/{outbox_id}/failed",
            json={"lease_token": lease_token, "error": error[:1000]},
        )

    # ---- durable campaign event notification outbox
    async def claim_campaign_event_outbox(self, limit: int = 20) -> list[dict]:
        return await self._request(
            "POST",
            "/bot/admin/campaign-events/outbox/claim",
            params={"limit": limit},
        )

    async def acknowledge_campaign_event_sent(
        self, outbox_id: str, lease_token: str
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/admin/campaign-events/outbox/{outbox_id}/sent",
            json={"lease_token": lease_token},
        )

    async def fail_campaign_event_outbox(
        self, outbox_id: str, lease_token: str, error: str
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/admin/campaign-events/outbox/{outbox_id}/failed",
            json={"lease_token": lease_token, "error": error[:1000]},
        )

    # ---- durable manual reward-delivery notification outbox
    async def claim_reward_delivery_outbox(self, limit: int = 20) -> list[dict]:
        return await self._request(
            "POST",
            "/bot/admin/reward-deliveries/outbox/claim",
            params={"limit": limit},
        )

    async def acknowledge_reward_delivery_sent(
        self, outbox_id: str, lease_token: str
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/admin/reward-deliveries/outbox/{outbox_id}/sent",
            json={"lease_token": lease_token},
        )

    async def fail_reward_delivery_outbox(
        self, outbox_id: str, lease_token: str, error: str
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/admin/reward-deliveries/outbox/{outbox_id}/failed",
            json={"lease_token": lease_token, "error": error[:1000]},
        )

    # ---- durable product notification outbox
    async def claim_product_notification_outbox(self, limit: int = 20) -> list[dict]:
        return await self._request(
            "POST",
            "/bot/product-notifications/outbox/claim",
            params={"limit": limit},
        )

    async def acknowledge_product_notification_sent(
        self, outbox_id: str, lease_token: str
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/product-notifications/outbox/{outbox_id}/sent",
            json={"lease_token": lease_token},
        )

    async def fail_product_notification_outbox(
        self,
        outbox_id: str,
        lease_token: str,
        error: str,
        permanent: bool = False,
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/product-notifications/outbox/{outbox_id}/failed",
            json={
                "lease_token": lease_token,
                "error": error[:1000],
                "permanent": permanent,
            },
        )

    # ---- durable wallet deposit notification outbox
    async def claim_wallet_deposit_notification_outbox(
        self, limit: int = 20
    ) -> list[dict]:
        return await self._request(
            "POST",
            "/bot/wallet-deposit-notifications/outbox/claim",
            params={"limit": limit},
        )

    async def acknowledge_wallet_deposit_notification_sent(
        self, outbox_id: str, lease_token: str
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/wallet-deposit-notifications/outbox/{outbox_id}/sent",
            json={"lease_token": lease_token},
        )

    async def fail_wallet_deposit_notification_outbox(
        self,
        outbox_id: str,
        lease_token: str,
        error: str,
        permanent: bool = False,
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/wallet-deposit-notifications/outbox/{outbox_id}/failed",
            json={
                "lease_token": lease_token,
                "error": error[:1000],
                "permanent": permanent,
            },
        )

    # ---- durable wallet transaction notification outbox
    async def claim_wallet_transaction_notification_outbox(
        self, limit: int = 20
    ) -> list[dict]:
        return await self._request(
            "POST",
            "/bot/wallet-transaction-notifications/outbox/claim",
            params={"limit": limit},
        )

    async def acknowledge_wallet_transaction_notification_sent(
        self, outbox_id: str, lease_token: str
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/wallet-transaction-notifications/outbox/{outbox_id}/sent",
            json={"lease_token": lease_token},
        )

    async def fail_wallet_transaction_notification_outbox(
        self,
        outbox_id: str,
        lease_token: str,
        error: str,
        permanent: bool = False,
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/wallet-transaction-notifications/outbox/{outbox_id}/failed",
            json={
                "lease_token": lease_token,
                "error": error[:1000],
                "permanent": permanent,
            },
        )

    # ---- durable customer reward notification outbox
    async def claim_reward_customer_notification_outbox(
        self, limit: int = 20
    ) -> list[dict]:
        return await self._request(
            "POST",
            "/bot/reward-customer-notifications/outbox/claim",
            params={"limit": limit},
        )

    async def acknowledge_reward_customer_notification_sent(
        self, outbox_id: str, lease_token: str
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/reward-customer-notifications/outbox/{outbox_id}/sent",
            json={"lease_token": lease_token},
        )

    async def fail_reward_customer_notification_outbox(
        self,
        outbox_id: str,
        lease_token: str,
        error: str,
        permanent: bool = False,
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/reward-customer-notifications/outbox/{outbox_id}/failed",
            json={
                "lease_token": lease_token,
                "error": error[:1000],
                "permanent": permanent,
            },
        )

    # ---- durable campaign activation notifications
    async def claim_campaign_notification_outbox(
        self, limit: int = 20
    ) -> list[dict]:
        return await self._request(
            "POST",
            "/bot/campaign-notifications/outbox/claim",
            params={"limit": limit},
        )

    async def acknowledge_campaign_notification_sent(
        self, outbox_id: str, lease_token: str
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/campaign-notifications/outbox/{outbox_id}/sent",
            json={"lease_token": lease_token},
        )

    async def fail_campaign_notification_outbox(
        self,
        outbox_id: str,
        lease_token: str,
        error: str,
        permanent: bool = False,
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/campaign-notifications/outbox/{outbox_id}/failed",
            json={
                "lease_token": lease_token,
                "error": error[:1000],
                "permanent": permanent,
            },
        )

    # ---- durable public activity announcements
    async def claim_public_activity_outbox(
        self, limit: int = 20
    ) -> list[dict]:
        return await self._request(
            "POST",
            "/bot/public-activity/outbox/claim",
            params={"limit": limit},
        )

    async def acknowledge_public_activity_sent(
        self, outbox_id: str, lease_token: str
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/public-activity/outbox/{outbox_id}/sent",
            json={"lease_token": lease_token},
        )

    async def fail_public_activity_outbox(
        self,
        outbox_id: str,
        lease_token: str,
        error: str,
        permanent: bool = False,
    ) -> dict:
        return await self._request(
            "POST",
            f"/bot/public-activity/outbox/{outbox_id}/failed",
            json={
                "lease_token": lease_token,
                "error": error[:1000],
                "permanent": permanent,
            },
        )

    async def admin_review_order(
        self, order_number: str, admin_telegram_id: int
    ) -> dict:
        return await self._request(
            "GET",
            f"/bot/admin/review-orders/{order_number}",
            params={"admin_telegram_id": admin_telegram_id},
        )
