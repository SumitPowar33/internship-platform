"""Payment providers. Only `manual` exists for now: an admin confirms payment by hand.

Razorpay plugs in later behind the same interface (needs company registration and keys,
which Sumit will provide; never put real keys in code).
"""

from dataclasses import dataclass
from typing import Protocol

from app.config import get_settings


@dataclass
class PaymentOrder:
    provider: str
    amount_inr: int
    status: str  # "pending" until confirmed
    message: str


class PaymentProvider(Protocol):
    name: str

    def create_order(self, enrollment_id: int, amount_inr: int) -> PaymentOrder: ...


class ManualPaymentProvider:
    name = "manual"

    def create_order(self, enrollment_id: int, amount_inr: int) -> PaymentOrder:
        return PaymentOrder(
            provider=self.name,
            amount_inr=amount_inr,
            status="pending",
            message="Your seat is reserved. The InternForge team will confirm your payment and start your program.",
        )


def get_payment_provider() -> PaymentProvider:
    name = get_settings().payment_provider
    if name == "manual":
        return ManualPaymentProvider()
    raise RuntimeError(f"Payment provider '{name}' is not set up yet")
