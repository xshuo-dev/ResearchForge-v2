"""Plans, credits, usage accounting, pricing, orders and the payment sandbox (P6-01..P6-08).

The rule this package exists to enforce: a number shown to a user must be either
measured or explicitly unknown. Nothing here guesses a price, nothing here mutates a
ledger row (corrections are new rows with their own idempotency key), and nothing here
can take a real payment.
"""

from .ledger import CreditLedger, InsufficientCredits, LedgerError
from .orders import OrderError, OrderNotFound, OrderService
from .payments import (
    LIVE_PROVIDERS,
    SANDBOX_PROVIDER,
    LivePaymentsRefused,
    PaymentError,
    SandboxProvider,
    WebhookSignatureError,
    resolve_provider,
)
from .plans import PLAN_LIMITS, Plan, PlanCatalog, PlanError
from .pricing import Price, PricingError, PricingRegistry
from .service import BillingService, derive_sandbox_secret
from .usage import HoldAlreadyClosed, HoldNotFound, UsageAccounting, UsageError

__all__ = [
    "Plan",
    "PlanCatalog",
    "PlanError",
    "PLAN_LIMITS",
    "Price",
    "PricingRegistry",
    "PricingError",
    "CreditLedger",
    "LedgerError",
    "InsufficientCredits",
    "UsageAccounting",
    "UsageError",
    "HoldAlreadyClosed",
    "HoldNotFound",
    "OrderService",
    "OrderError",
    "OrderNotFound",
    "SandboxProvider",
    "PaymentError",
    "WebhookSignatureError",
    "LivePaymentsRefused",
    "resolve_provider",
    "SANDBOX_PROVIDER",
    "LIVE_PROVIDERS",
    "BillingService",
    "derive_sandbox_secret",
]
