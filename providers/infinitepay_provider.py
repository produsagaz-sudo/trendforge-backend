"""
InfinitePay Checkout Integrado Provider

Official API:
- Create link: POST https://api.checkout.infinitepay.io/links
- Verify payment: POST https://api.checkout.infinitepay.io/payment_check

No API Key required. Uses `handle` (InfiniteTag) as identification.
Prices in centavos (integer). R$119.90 = 11990.

Webhook has NO cryptographic signature — always verify via payment_check.
"""

from providers.payment_provider import PaymentProvider
from typing import Optional
import aiohttp
import os
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

INFINITEPAY_API_BASE = "https://api.checkout.infinitepay.io"


class InfinitePayProvider(PaymentProvider):

    def __init__(self):
        self.handle = os.environ.get("INFINITEPAY_HANDLE", "trendforge")
        self.base_url = os.environ.get("INFINITEPAY_API_BASE_URL", INFINITEPAY_API_BASE)
        self.frontend_url = os.environ.get("FRONTEND_URL", "")
        self.backend_url = os.environ.get("REACT_APP_BACKEND_URL", self.frontend_url)

    def _reais_to_centavos(self, value_reais: float) -> int:
        """Convert R$ float to integer centavos. R$119.90 -> 11990"""
        return int(round(value_reais * 100))

    async def create_payment(self, order_id: str, amount: float, method: str, customer: dict, **kwargs) -> dict:
        """
        Create an InfinitePay Checkout link.
        
        kwargs expected:
          - order_nsu: str (unique order identifier)
          - items: list[dict] with keys: description, quantity, price (in R$)
          - shipping_price: float (in R$, optional)
          - address: dict (optional)
        """
        order_nsu = kwargs.get("order_nsu", order_id)
        items_data = kwargs.get("items", [])
        shipping_price = kwargs.get("shipping_price", 0)
        address = kwargs.get("address", {})

        # Build items payload for InfinitePay
        ip_items = []
        for item in items_data:
            price_centavos = self._reais_to_centavos(item.get("price", 0))
            if price_centavos <= 0:
                logger.warning(f"[InfinitePay] Skipping item with price <= 0: {item.get('description')}")
                continue
            ip_items.append({
                "description": item.get("description", "Produto"),
                "quantity": item.get("quantity", 1),
                "price": price_centavos,
            })

        # Add shipping as a line item if present (InfinitePay has no dedicated shipping field)
        if shipping_price and shipping_price > 0:
            ip_items.append({
                "description": "Frete",
                "quantity": 1,
                "price": self._reais_to_centavos(shipping_price),
            })

        if not ip_items:
            logger.error(f"[InfinitePay] No valid items for order {order_nsu}")
            return {
                "payment_id": order_nsu,
                "order_id": order_id,
                "status": "error",
                "error": "Nenhum item com preco valido",
                "checkout_url": None,
            }

        # Build redirect and webhook URLs
        redirect_url = f"{self.frontend_url}/order/pending?id={order_id}"
        webhook_url = f"{self.backend_url}/api/webhooks/infinitepay"

        payload = {
            "handle": self.handle,
            "order_nsu": order_nsu,
            "redirect_url": redirect_url,
            "webhook_url": webhook_url,
            "items": ip_items,
        }

        # Add customer data if available
        if customer.get("name"):
            payload["customer_name"] = customer["name"]
        if customer.get("email"):
            payload["customer_email"] = customer["email"]
        if customer.get("phone"):
            payload["customer_phone"] = customer["phone"]

        logger.info(f"[InfinitePay] Creating checkout for order_nsu={order_nsu}, amount=R${amount:.2f}, items={len(ip_items)}")

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}/links",
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=15),
                    headers={"Content-Type": "application/json"}
                ) as resp:
                    resp_text = await resp.text()
                    
                    if resp.status not in (200, 201):
                        logger.error(f"[InfinitePay] Error creating checkout: HTTP {resp.status} - {resp_text}")
                        return {
                            "payment_id": order_nsu,
                            "order_id": order_id,
                            "status": "error",
                            "error": f"InfinitePay returned HTTP {resp.status}",
                            "checkout_url": None,
                        }

                    data = await resp.json() if "application/json" in resp.headers.get("content-type", "") else {}
                    
                    checkout_url = data.get("checkout_url") or data.get("url") or data.get("link")
                    slug = data.get("slug", "")

                    logger.info(f"[InfinitePay] Checkout created: order_nsu={order_nsu}, slug={slug}, url={checkout_url}")

                    return {
                        "payment_id": order_nsu,
                        "order_id": order_id,
                        "amount": amount,
                        "method": method,
                        "status": "pending",
                        "checkout_url": checkout_url,
                        "slug": slug,
                        "provider": "infinitepay",
                        "created_at": datetime.now(timezone.utc).isoformat(),
                    }

        except aiohttp.ClientError as e:
            logger.error(f"[InfinitePay] Connection error: {e}")
            return {
                "payment_id": order_nsu,
                "order_id": order_id,
                "status": "error",
                "error": f"Connection error: {str(e)}",
                "checkout_url": None,
            }
        except Exception as e:
            logger.error(f"[InfinitePay] Unexpected error: {e}")
            return {
                "payment_id": order_nsu,
                "order_id": order_id,
                "status": "error",
                "error": str(e),
                "checkout_url": None,
            }

    async def get_payment(self, payment_id: str, **kwargs) -> dict:
        """
        Verify payment status via payment_check endpoint.
        
        kwargs expected:
          - transaction_nsu: str
          - slug: str
        """
        transaction_nsu = kwargs.get("transaction_nsu", "")
        slug = kwargs.get("slug", "")

        payload = {
            "handle": self.handle,
            "order_nsu": payment_id,
        }
        if transaction_nsu:
            payload["transaction_nsu"] = transaction_nsu
        if slug:
            payload["slug"] = slug

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}/payment_check",
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=10),
                    headers={"Content-Type": "application/json"}
                ) as resp:
                    if resp.status != 200:
                        resp_text = await resp.text()
                        logger.warning(f"[InfinitePay] payment_check failed: HTTP {resp.status} - {resp_text}")
                        return {"payment_id": payment_id, "status": "unknown", "paid": False}

                    data = await resp.json()
                    paid = data.get("paid", False)
                    
                    return {
                        "payment_id": payment_id,
                        "status": "confirmed" if paid else "pending",
                        "paid": paid,
                        "amount": data.get("amount"),
                        "capture_method": data.get("capture_method"),
                        "raw": data,
                    }

        except Exception as e:
            logger.error(f"[InfinitePay] payment_check error: {e}")
            return {"payment_id": payment_id, "status": "unknown", "paid": False}

    async def cancel_payment(self, payment_id: str) -> dict:
        """
        InfinitePay Checkout Integrado does NOT support cancellation via API.
        The checkout link expires automatically.
        """
        logger.info(f"[InfinitePay] cancel_payment called for {payment_id} — not supported via API, link expires automatically")
        return {"payment_id": payment_id, "status": "cancel_not_supported", "message": "InfinitePay checkout links expire automatically"}

    async def refund(self, payment_id: str, amount: Optional[float] = None) -> dict:
        """
        InfinitePay Checkout Integrado does NOT support refund via this API.
        Refunds must be processed directly in the InfinitePay dashboard.
        """
        logger.info(f"[InfinitePay] refund called for {payment_id} — must be done via InfinitePay dashboard")
        return {"payment_id": payment_id, "status": "refund_not_supported", "message": "Process refund via InfinitePay dashboard"}

    async def confirm_webhook(self, payload: dict, headers: dict) -> dict:
        """
        Process InfinitePay webhook.
        
        IMPORTANT: InfinitePay does NOT sign webhooks.
        We MUST verify via payment_check before trusting.
        """
        order_nsu = payload.get("order_nsu", "")
        transaction_nsu = payload.get("transaction_nsu", "")
        slug = payload.get("slug", "")
        event = payload.get("event", payload.get("status", ""))

        logger.info(f"[InfinitePay] Webhook received: order_nsu={order_nsu}, transaction_nsu={transaction_nsu}, event={event}")

        if not order_nsu:
            logger.warning("[InfinitePay] Webhook missing order_nsu")
            return {"payment_id": "", "status": "invalid", "verified": False}

        # VERIFY via payment_check — never trust webhook payload alone
        verification = await self.get_payment(
            order_nsu,
            transaction_nsu=transaction_nsu,
            slug=slug
        )

        is_paid = verification.get("paid", False)
        status = "confirmed" if is_paid else "pending"

        logger.info(f"[InfinitePay] Webhook verified: order_nsu={order_nsu}, paid={is_paid}")

        return {
            "payment_id": order_nsu,
            "transaction_nsu": transaction_nsu,
            "status": status,
            "verified": True,
            "paid": is_paid,
            "capture_method": verification.get("capture_method"),
        }
