from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=50,
                                           pattern=r"^[\p{L}\p{N}_-]+$")]
Password = Annotated[str, Field(min_length=8, max_length=128)]


class UserProfile(BaseModel):
    id: int
    username: str
    email: str
    avatar_url: str | None
    created_at: datetime
    last_login_at: datetime | None


class Account(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: Username
    email: EmailStr = Field(max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class Register(Account):
    password: Password


class Login(BaseModel):
    identifier: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    password: str = Field(min_length=1, max_length=128)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: Password


class SessionResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserProfile
