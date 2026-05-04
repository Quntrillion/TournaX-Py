from pydantic import BaseModel, EmailStr
from typing import Optional


class SendRegisterOtpRequest(BaseModel):
    email: EmailStr


class VerifyOtpRequest(BaseModel):
    email: EmailStr
    otp: str


class RegisterRequest(BaseModel):
    email: EmailStr
    otp: str
    password: str
    referralCode: Optional[str] = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    otp: str
    password: str


class UserProfileResponse(BaseModel):
    id: int
    email: str
    name: Optional[str]
    handle: Optional[str]
    avatar: Optional[str]
    game: Optional[str]
    role: str
    balance: str
    silverCoins: int
    profileSetup: bool
    status: str
    trustScore: int
    trustTier: str
    elo: int
    eloTier: str
    earlyBird: bool
    referralCode: Optional[str]
    equippedFrame: Optional[str]
    equippedBadge: Optional[str]
    equippedHandleColor: Optional[str]

    class Config:
        from_attributes = True
