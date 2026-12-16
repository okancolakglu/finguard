from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field

# NIST SP 800-63B: favour length over composition rules. The upper bound caps the
# hashing work an attacker can force per request.
PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128

NormalizedEmail = Annotated[EmailStr, AfterValidator(str.lower)]
Password = Annotated[str, Field(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)]


class RegisterRequest(BaseModel):
    email: NormalizedEmail
    password: Password


class LoginRequest(BaseModel):
    email: NormalizedEmail
    # No policy check here: an old password must still be able to log in.
    password: Annotated[str, Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)]


class RefreshRequest(BaseModel):
    refresh_token: Annotated[str, Field(min_length=1, max_length=256)]


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - OAuth2 token type label
    expires_in: int = Field(description="Access-token lifetime in seconds.")
