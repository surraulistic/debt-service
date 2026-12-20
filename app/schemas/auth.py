import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
)

NormalizedEmail = Annotated[EmailStr, Field(max_length=255), AfterValidator(str.lower)]


class RegisterRequest(BaseModel):
    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]+$"
        ),
    ]
    email: NormalizedEmail
    password: SecretStr = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def require_letter_and_digit(cls, value: SecretStr) -> SecretStr:
        password = value.get_secret_value()
        if not re.search(r"[A-Za-zА-Яа-яЁё]", password) or not re.search(
            r"[0-9]", password
        ):
            raise ValueError("Пароль должен содержать букву и цифру")
        return value


class LoginRequest(BaseModel):
    email: NormalizedEmail
    password: SecretStr


class RefreshRequest(BaseModel):
    refresh_token: SecretStr


class UserPublic(BaseModel):
    id: int
    name: str
    email: EmailStr
    created_at: datetime


class AuthTokensResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserPublic
