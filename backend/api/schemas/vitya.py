from datetime import date as dt_date, datetime
import re
from typing import Optional, Union

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


def _validate_iso_date(v: Optional[str]) -> Optional[str]:
    """Validate and normalize date strings to strict ISO 8601 YYYY-MM-DD format."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        try:
            parsed = datetime.fromisoformat(s).date()
            return parsed.isoformat()
        except Exception:
            raise ValueError("Date must be in YYYY-MM-DD format (e.g. 2026-10-15)")
    try:
        dt_date.fromisoformat(s)
    except Exception:
        raise ValueError("Invalid calendar date")
    return s


def _validate_time_format(v: Optional[str]) -> Optional[str]:
    """Validate time string to HH:MM or HH:MM:SS format."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    if not re.match(r"^\d{1,2}:\d{2}(:\d{2})?$", s):
        raise ValueError("Time must be in HH:MM format (e.g. 14:30)")
    return s


# ---------------------------
# AUTH
# ---------------------------
class Register(BaseModel):
    name: str = Field(..., min_length=1)
    username: str = Field(..., min_length=1)
    email: EmailStr
    password: str = Field(..., min_length=8)


class Login(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8)


class RefreshTokenRequest(BaseModel):
    refresh_token: Optional[str] = None


# ---------------------------
# USER / PROFILE
# ---------------------------
class UserUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1)
    username: Optional[str] = Field(None, min_length=1)
    email: Optional[EmailStr] = None
    profile_pic: Optional[str] = None
    bio: Optional[str] = None


class UserResponse(BaseModel):
    id: int
    name: str
    username: str
    email: EmailStr
    profile_pic: Optional[str] = None
    bio: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    message: Optional[str] = "Success"
    token: str
    access_token: str
    refresh_token: Optional[str] = None
    token_type: str = "bearer"
    user: Optional[Union[UserResponse, dict]] = None

    model_config = ConfigDict(from_attributes=True)


# ---------------------------
# INCOME
# ---------------------------
class IncomeCreate(BaseModel):
    amount: float = Field(..., gt=0, description="Amount must be greater than 0")
    source: str = Field(..., min_length=1)
    date: Optional[Union[datetime, dt_date, str]] = None


class IncomeUpdate(BaseModel):
    amount: Optional[float] = Field(None, gt=0)
    source: Optional[str] = Field(None, min_length=1)
    date: Optional[Union[datetime, dt_date, str]] = None


class IncomeResponse(BaseModel):
    id: int
    amount: float
    source: str
    date: datetime
    user_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# ---------------------------
# EXPENSE
# ---------------------------
class ExpenseCreate(BaseModel):
    amount: float = Field(..., gt=0, description="Amount must be greater than 0")
    category: str = Field(..., min_length=1)
    description: Optional[str] = None
    date: Optional[Union[datetime, dt_date, str]] = None


class ExpenseUpdate(BaseModel):
    amount: Optional[float] = Field(None, gt=0)
    category: Optional[str] = Field(None, min_length=1)
    description: Optional[str] = None
    date: Optional[Union[datetime, dt_date, str]] = None


class ExpenseResponse(BaseModel):
    id: int
    amount: float
    category: str
    description: Optional[str] = None
    date: datetime
    user_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# ---------------------------
# BUDGET & ALERTS
# ---------------------------
class BudgetCreate(BaseModel):
    category: str = Field(..., min_length=1)
    monthly_limit: float = Field(..., gt=0, description="Monthly budget limit must be greater than 0")


class BudgetUpdate(BaseModel):
    category: Optional[str] = Field(None, min_length=1)
    monthly_limit: Optional[float] = Field(None, gt=0)


class BudgetResponse(BaseModel):
    id: int
    category: str
    monthly_limit: float
    user_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class BudgetAlertStatus(BaseModel):
    category: str
    monthly_limit: float
    current_spend: float
    percentage_used: float
    status: str  # NORMAL, WARNING, EXCEEDED
    message: str


# ---------------------------
# CHAT
# ---------------------------
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)


class ChatResponse(BaseModel):
    reply: str


class ChatMessageResponse(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# ---------------------------
# NOTE
# ---------------------------
class NoteCreate(BaseModel):
    content: str = Field(..., min_length=1)


class NoteUpdate(BaseModel):
    content: Optional[str] = Field(None, min_length=1)


class NoteResponse(BaseModel):
    id: int
    content: str
    user_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# ---------------------------
# TASK
# ---------------------------
class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1)


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1)


class TaskResponse(BaseModel):
    id: int
    title: str
    user_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# ---------------------------
# CALENDAR EVENT
# ---------------------------
class CalendarEventCreate(BaseModel):
    title: str = Field(..., min_length=1)
    date: str = Field(..., min_length=1, description="Event date in YYYY-MM-DD format")
    time: Optional[str] = None
    description: Optional[str] = None

    @field_validator("date")
    @classmethod
    def validate_date(cls, v: str) -> str:
        res = _validate_iso_date(v)
        if not res:
            raise ValueError("Event date cannot be empty")
        return res

    @field_validator("time")
    @classmethod
    def validate_time(cls, v: Optional[str]) -> Optional[str]:
        return _validate_time_format(v)


class CalendarEventUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1)
    date: Optional[str] = Field(None, min_length=1)
    time: Optional[str] = None
    description: Optional[str] = None

    @field_validator("date")
    @classmethod
    def validate_date(cls, v: Optional[str]) -> Optional[str]:
        return _validate_iso_date(v)

    @field_validator("time")
    @classmethod
    def validate_time(cls, v: Optional[str]) -> Optional[str]:
        return _validate_time_format(v)


class CalendarEventResponse(BaseModel):
    id: int
    title: str
    date: str
    time: Optional[str] = None
    description: Optional[str] = None
    user_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# ---------------------------
# USER SETTINGS & PREFERENCES
# ---------------------------
class UserSettingsResponse(BaseModel):
    id: int
    user_id: int
    theme: str
    accent_color: str
    font_size: Optional[str] = "Medium"
    ai_model: Optional[str] = "GPT-4o (Default)"
    language: Optional[str] = "English (US)"
    response_style: Optional[str] = "Balanced"
    email_alerts: bool
    security_alerts: bool
    ai_updates: bool
    marketing: bool
    two_factor_enabled: bool
    data_privacy_opt_in: bool
    subscription_plan: str
    subscription_status: str

    model_config = ConfigDict(from_attributes=True)


class UserSettingsUpdate(BaseModel):
    theme: Optional[str] = None
    accent_color: Optional[str] = None
    font_size: Optional[str] = None
    ai_model: Optional[str] = None
    language: Optional[str] = None
    response_style: Optional[str] = None
    email_alerts: Optional[bool] = None
    security_alerts: Optional[bool] = None
    ai_updates: Optional[bool] = None
    marketing: Optional[bool] = None
    two_factor_enabled: Optional[bool] = None
    data_privacy_opt_in: Optional[bool] = None


class SupportTicketCreate(BaseModel):
    email: str = Field(..., min_length=3)
    subject: str = Field(..., min_length=1)
    category: Optional[str] = "General Inquiry"
    message: str = Field(..., min_length=1)


class SupportTicketResponse(BaseModel):
    id: int
    email: str
    subject: str
    category: str
    message: str
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8)


class SubscriptionSelectRequest(BaseModel):
    plan_name: str = Field(..., min_length=1)


# ---------------------------
# PRESENTATION BRAND PROFILE
# ---------------------------
class BrandProfileCreate(BaseModel):
    brand_name: Optional[str] = "My Brand"
    brand_logo: Optional[str] = None
    brand_color: Optional[str] = "#38bdf8"
    brand_secondary_color: Optional[str] = "#c084fc"
    brand_font: Optional[str] = "Inter"
    brand_footer: Optional[str] = ""


class BrandProfileResponse(BaseModel):
    id: int
    user_id: int
    brand_name: Optional[str] = "My Brand"
    brand_logo: Optional[str] = None
    brand_color: Optional[str] = "#38bdf8"
    brand_secondary_color: Optional[str] = "#c084fc"
    brand_font: Optional[str] = "Inter"
    brand_footer: Optional[str] = ""
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# ---------------------------
# SAVINGS GOALS
# ---------------------------
class SavingsGoalCreate(BaseModel):
    title: str = Field(..., min_length=1)
    target_amount: float = Field(..., gt=0, description="Target amount must be greater than 0")
    current_amount: Optional[float] = Field(0.0, ge=0)
    category: Optional[str] = None
    target_date: Optional[str] = None

    @field_validator("target_date")
    @classmethod
    def validate_target_date(cls, v: Optional[str]) -> Optional[str]:
        return _validate_iso_date(v)


class SavingsGoalUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1)
    target_amount: Optional[float] = Field(None, gt=0)
    current_amount: Optional[float] = Field(None, ge=0)
    category: Optional[str] = None
    target_date: Optional[str] = None
    is_completed: Optional[bool] = None

    @field_validator("target_date")
    @classmethod
    def validate_target_date(cls, v: Optional[str]) -> Optional[str]:
        return _validate_iso_date(v)


class SavingsDepositRequest(BaseModel):
    amount: float = Field(..., gt=0, description="Deposit amount must be greater than 0")


class SavingsGoalResponse(BaseModel):
    id: int
    user_id: int
    title: str
    target_amount: float
    current_amount: float
    percentage_completed: float = 0.0
    category: Optional[str] = None
    target_date: Optional[str] = None
    is_completed: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# ---------------------------
# RECURRING SUBSCRIPTIONS
# ---------------------------
class SubscriptionCreate(BaseModel):
    name: str = Field(..., min_length=1)
    amount: float = Field(..., gt=0)
    billing_cycle: Optional[str] = "monthly"
    category: Optional[str] = "Entertainment"
    next_due_date: Optional[str] = None
    auto_renew: Optional[bool] = True

    @field_validator("next_due_date")
    @classmethod
    def validate_due_date(cls, v: Optional[str]) -> Optional[str]:
        return _validate_iso_date(v)


class SubscriptionUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1)
    amount: Optional[float] = Field(None, gt=0)
    billing_cycle: Optional[str] = None
    category: Optional[str] = None
    next_due_date: Optional[str] = None
    auto_renew: Optional[bool] = None
    status: Optional[str] = None

    @field_validator("next_due_date")
    @classmethod
    def validate_due_date(cls, v: Optional[str]) -> Optional[str]:
        return _validate_iso_date(v)


class SubscriptionResponse(BaseModel):
    id: int
    user_id: int
    name: str
    amount: float
    billing_cycle: str
    category: str
    next_due_date: Optional[str] = None
    auto_renew: bool
    status: str
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class SubscriptionSummaryResponse(BaseModel):
    total_monthly_committed: float
    total_yearly_committed: float
    active_count: int
    subscriptions: list[SubscriptionResponse]


# ---------------------------
# AI FINANCIAL HEALTH & SUMMARY
# ---------------------------
class FinancialHealthScoreResponse(BaseModel):
    health_score: int
    grade: str  # Excellent, Good, Fair, Needs Attention
    savings_rate_pct: float
    expense_ratio_pct: float
    budget_adherence_pct: float
    subscription_ratio_pct: float
    recommendations: list[str]


class FinancialExecutiveSummaryResponse(BaseModel):
    summary_text: str
    generated_at: datetime