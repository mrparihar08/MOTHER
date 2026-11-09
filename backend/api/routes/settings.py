from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from passlib.context import CryptContext

from backend.api.database import get_db
from backend.api.models.vitya import User, UserSettings
from backend.api.schemas.vitya import (
    UserSettingsResponse,
    UserSettingsUpdate,
    ChangePasswordRequest,
    SubscriptionSelectRequest,
)
from backend.api.auth import AuthenticatedUser, token_required

router = APIRouter()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def get_or_create_settings(user_id: int, db: Session) -> UserSettings:
    settings = db.query(UserSettings).filter(UserSettings.user_id == user_id).first()
    if not settings:
        settings = UserSettings(
            user_id=user_id,
            theme="dark",
            accent_color="#8b5cf6",
            font_size="Medium",
            ai_model="GPT-4o (Default)",
            language="English (US)",
            response_style="Balanced",
            email_alerts=True,
            security_alerts=True,
            ai_updates=True,
            marketing=False,
            two_factor_enabled=False,
            data_privacy_opt_in=True,
            subscription_plan="Pro User",
            subscription_status="active",
        )
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


# ---------------------------
# GET SETTINGS
# ---------------------------
@router.get("", response_model=UserSettingsResponse)
@router.get("/", response_model=UserSettingsResponse)
def get_user_settings(
    db: Session = Depends(get_db),
    current_user: AuthenticatedUser = Depends(token_required),
):
    return get_or_create_settings(current_user.id, db)


# ---------------------------
# UPDATE SETTINGS
# ---------------------------
@router.put("", response_model=UserSettingsResponse)
@router.put("/", response_model=UserSettingsResponse)
def update_user_settings(
    update_data: UserSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: AuthenticatedUser = Depends(token_required),
):
    settings = get_or_create_settings(current_user.id, db)

    data = update_data.model_dump(exclude_unset=True)
    # Prevent privilege escalation: protect sensitive fields
    for protected in ("subscription_plan", "subscription_status", "user_id", "id"):
        data.pop(protected, None)

    for field, val in data.items():
        if hasattr(settings, field) and val is not None:
            setattr(settings, field, val)

    db.commit()
    db.refresh(settings)
    return settings


# ---------------------------
# CHANGE PASSWORD
# ---------------------------
@router.post("/change-password")
def change_password(
    req: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: AuthenticatedUser = Depends(token_required),
):
    user = db.query(User).filter(User.id == current_user.id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    if not pwd_context.verify(req.current_password, user.password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect current password",
        )

    if len(req.new_password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be at least 8 characters",
        )

    user.password = pwd_context.hash(req.new_password)
    db.commit()
    return {"message": "Password updated successfully"}


# ---------------------------
# SUBSCRIPTION
# ---------------------------
@router.get("/subscription")
def get_subscription(
    db: Session = Depends(get_db),
    current_user: AuthenticatedUser = Depends(token_required),
):
    settings = get_or_create_settings(current_user.id, db)
    return {
        "user_id": current_user.id,
        "plan_name": settings.subscription_plan,
        "status": settings.subscription_status,
        "ai_quota_used": 142,
        "ai_quota_total": 1000 if settings.subscription_plan == "Pro User" else (100 if settings.subscription_plan == "Free Tier" else 10000),
        "storage_used_gb": 1.2,
        "storage_total_gb": 10 if settings.subscription_plan == "Pro User" else (1 if settings.subscription_plan == "Free Tier" else 100),
    }


@router.post("/subscription/select")
def select_subscription(
    req: SubscriptionSelectRequest,
    db: Session = Depends(get_db),
    current_user: AuthenticatedUser = Depends(token_required),
):
    requested_plan = req.plan_name.strip()
    # Allow self-activation only for Free Tier
    if requested_plan.lower() in ("free", "free tier", "basic"):
        settings = get_or_create_settings(current_user.id, db)
        settings.subscription_plan = "Free Tier"
        settings.subscription_status = "active"
        db.commit()
        db.refresh(settings)
        return {
            "message": "Switched to Free Tier plan.",
            "plan_name": settings.subscription_plan,
            "status": settings.subscription_status,
        }

    # Paid plans require checkout/webhook confirmation to prevent privilege escalation
    raise HTTPException(
        status_code=status.HTTP_402_PAYMENT_REQUIRED,
        detail=f"Subscription plan '{requested_plan}' requires payment verification. Please complete checkout to upgrade.",
    )
