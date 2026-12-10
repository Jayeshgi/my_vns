from enum import Enum


class PlanStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    DELETED = "DELETED"


class PlanType(str, Enum):
    FREE = "FREE"
    MASKED = "MASKED"
    PREMIUM = "PREMIUM"


class SubscriptionStatus(str, Enum):
    ACTIVE = "ACTIVE"
    PENDING = "PENDING"
    CANCELLED = "CANCELLED"


class PaymentStatus(str, Enum):
    CREATED = "CREATED"
    PAID = "PAID"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class PaymentProviderName(str, Enum):
    MOCK = "MOCK"
    RAZORPAY = "RAZORPAY"


class VerificationStatus(str, Enum):
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"


class LookupResult(str, Enum):
    FOUND = "FOUND"
    NOT_FOUND = "NOT_FOUND"


class AlertType(str, Enum):
    ACCIDENT = "ACCIDENT"
    ILLEGAL_PARKING = "ILLEGAL_PARKING"


class AlertStatus(str, Enum):
    RESOLVED = "RESOLVED"
    PENDING = "PENDING"
    REJECTED = "REJECTED"


class AlertSeverity(str, Enum):
    MINOR = "MINOR"
    MODERATE = "MODERATE"
    SEVERE = "SEVERE"
