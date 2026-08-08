from abc import ABC, abstractmethod
from typing import Optional
import uuid
from datetime import datetime, timezone
import logging
import os

logger = logging.getLogger(__name__)


class PaymentProvider(ABC):
    """
    Interface for payment providers.
    Select via PAYMENT_PROVIDER env var: "infinitepay" or "fake"
    """

    @abstractmethod
    async def create_payment(self, order_id: str, amount: float, method: str, customer: dict, **kwargs) -> dict:
        pass

    @abstractmethod
    async def get_payment(self, payment_id: str, **kwargs) -> dict:
        pass

    @abstractmethod
    async def cancel_payment(self, payment_id: str) -> dict:
        pass

    @abstractmethod
    async def refund(self, payment_id: str, amount: Optional[float] = None) -> dict:
        pass

    @abstractmethod
    async def confirm_webhook(self, payload: dict, headers: dict) -> dict:
        pass


class FakePaymentProvider(PaymentProvider):
    """Fake provider for development/testing. Set PAYMENT_PROVIDER=fake"""

    def __init__(self):
        self._payments = {}

    async def create_payment(self, order_id: str, amount: float, method: str, customer: dict, **kwargs) -> dict:
        payment_id = kwargs.get("order_nsu", f"fake_{uuid.uuid4().hex[:12]}")
        payment = {
            "payment_id": payment_id,
            "order_id": order_id,
            "amount": amount,
            "method": method,
            "status": "pending",
            "provider": "fake",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        if method == "pix":
            payment["pix_code"] = f"00020126580014br.gov.bcb.pix0136{uuid.uuid4()}5204000053039865802BR5925TREND FORGE6009RJ62070503***6304FAKE"
            payment["checkout_url"] = None
        else:
            payment["checkout_url"] = f"https://fake-checkout.example.com/{payment_id}"

        self._payments[payment_id] = payment
        logger.info(f"[FakePayment] Created {payment_id}: R${amount:.2f} via {method}")
        return payment

    async def get_payment(self, payment_id: str, **kwargs) -> dict:
        return self._payments.get(payment_id, {"payment_id": payment_id, "status": "not_found", "paid": False})

    async def cancel_payment(self, payment_id: str) -> dict:
        if payment_id in self._payments:
            self._payments[payment_id]["status"] = "cancelled"
        return {"payment_id": payment_id, "status": "cancelled"}

    async def refund(self, payment_id: str, amount: Optional[float] = None) -> dict:
        if payment_id in self._payments:
            self._payments[payment_id]["status"] = "refunded"
        return {"payment_id": payment_id, "status": "refunded"}

    async def confirm_webhook(self, payload: dict, headers: dict) -> dict:
        payment_id = payload.get("payment_id") or payload.get("order_nsu", "")
        action = payload.get("action", "payment.confirmed")
        if payment_id in self._payments:
            if "confirmed" in action:
                self._payments[payment_id]["status"] = "confirmed"
            elif "failed" in action:
                self._payments[payment_id]["status"] = "failed"
        return {
            "payment_id": payment_id,
            "status": self._payments.get(payment_id, {}).get("status", "confirmed"),
            "verified": True,
            "paid": self._payments.get(payment_id, {}).get("status") == "confirmed",
        }


# ──────────────────────────────────────────────────────
# PROVIDER SELECTION via PAYMENT_PROVIDER env var
# ──────────────────────────────────────────────────────

_provider_instance = None

def get_payment_provider() -> PaymentProvider:
    global _provider_instance
    if _provider_instance is None:
        provider_name = os.environ.get("PAYMENT_PROVIDER", "fake").lower().strip()

        if provider_name == "infinitepay":
            from providers.infinitepay_provider import InfinitePayProvider
            _provider_instance = InfinitePayProvider()
            logger.info(f"[Payment] Using InfinitePayProvider (handle={_provider_instance.handle})")
        else:
            _provider_instance = FakePaymentProvider()
            logger.info("[Payment] Using FakePaymentProvider")

    return _provider_instance
