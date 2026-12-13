"""Request and response schemas for model serving."""

from typing import Optional, List
from datetime import datetime, timezone
from pydantic import BaseModel, Field, ConfigDict


class TransactionRequest(BaseModel):
    """Transaction inference request schema containing all 33 input features."""

    model_config = ConfigDict(extra="ignore")

    # Identifiers
    transaction_id: str = Field(..., description="Unique transaction identifier")
    customer_id: Optional[str] = Field(None, description="Unique customer identifier")
    merchant_id: Optional[str] = Field(None, description="Unique merchant identifier")
    device_id: Optional[str] = Field(None, description="Unique device identifier")

    # Transaction Amounts & Balances
    amount: float = Field(..., ge=0, description="Transaction amount")
    currency: str = Field("USD", description="Currency code (e.g. USD, EUR, NGN)")
    old_balance: float = Field(0.0, description="Account balance prior to transaction")
    new_balance: float = Field(0.0, description="Account balance after transaction")
    balance_delta_check: float = Field(0.0, description="Calculated balance change delta")
    credit_limit: float = Field(0.0, ge=0, description="Customer credit limit")
    credit_utilization: float = Field(0.0, ge=0, le=1.0, description="Current credit utilization ratio [0.0 - 1.0]")
    credit_score: float = Field(650.0, ge=300, le=850, description="Credit bureau score")

    # Time Features
    transaction_hour: int = Field(..., ge=0, le=23, description="Hour of the day [0-23]")
    transaction_dow: int = Field(..., ge=0, le=6, description="Day of week [0=Mon, 6=Sun]")
    is_weekend: int = Field(0, ge=0, le=1, description="Binary flag: 1 if weekend, else 0")
    is_holiday: int = Field(0, ge=0, le=1, description="Binary flag: 1 if public holiday, else 0")
    month: int = Field(..., ge=1, le=12, description="Month of year [1-12]")
    quarter: int = Field(..., ge=1, le=4, description="Quarter of year [1-4]")

    # Merchant & Channel Categorization
    mcc_code: Optional[str] = Field(None, description="Merchant Category Code string/integer")
    mcc_category: str = Field("unknown", description="Normalized category (e.g., Electronics, Grocery)")
    merchant_sector: str = Field("unknown", description="Industry sector (e.g., Retail, Travel)")
    payment_rail: str = Field("CARD", description="Payment channel (e.g., CARD, ACH, CRYPTO_GATEWAY, WIRE)")
    transaction_status: str = Field("COMPLETED", description="Transaction status (e.g., PENDING, COMPLETED)")

    # Channel & Device Signals
    is_international: int = Field(0, ge=0, le=1, description="Binary flag: 1 if cross-border")
    is_round_amount: int = Field(0, ge=0, le=1, description="Binary flag: 1 if round numerical amount")
    device_type: str = Field("unknown", description="Device category (e.g., Mobile, Desktop, POS)")
    device_os: str = Field("unknown", description="Operating system (e.g., Android, iOS, Windows)")
    trusted_device_count: int = Field(0, ge=0, description="Count of previously verified devices")
    new_device_flag: int = Field(0, ge=0, le=1, description="Binary flag: 1 if first time seen device")

    # Geolocation & Account Context
    city: str = Field("unknown", description="Transaction origin city")
    country: str = Field("unknown", description="ISO country code (e.g., US, NG, GB)")
    distance_from_home_km: float = Field(0.0, ge=0, description="Calculated distance in km from home base")
    account_type: str = Field("unknown", description="Account classification (e.g., SAVINGS, CHECKING)")
    customer_segment: str = Field("unknown", description="Customer tier (e.g., RETAIL, SME, CORPORATE)")
    account_age_days: float = Field(0.0, ge=0, description="Account age in days")
    transaction_velocity_1h: float = Field(0.0, ge=0, description="Number of transactions initiated in last hour")


class PredictionResponse(BaseModel):
    """Inference result schema matching production gateway specifications."""

    transaction_id: str
    is_fraud: bool
    fraud_probability: float
    certainty_pct: float
    risk_level: str
    decision: str
    model_version: str
    inference_latency_ms: float
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class BatchPredictionResponse(BaseModel):
    """Batch prediction result schema."""

    predictions: List[PredictionResponse]
    total_processed: int
    batch_latency_ms: float


class HealthResponse(BaseModel):
    """Liveness probe response."""

    status: str
    service: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ReadinessResponse(BaseModel):
    """Readiness probe response validating dependencies."""

    status: str
    model_loaded: bool
    database_connected: bool
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
