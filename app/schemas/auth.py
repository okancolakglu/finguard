from typing import Annotated, Final, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    ValidationInfo,
    field_validator,
)
from pydantic.config import JsonDict
from pydantic_core import PydanticCustomError

from app.core.password_policy import PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH, password_problem

NormalizedEmail = Annotated[EmailStr, AfterValidator(str.lower)]
Password = Annotated[str, Field(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)]


# Shown in the OpenAPI examples only; not a credential of any environment.
_EXAMPLE_PASSWORD: Final = "violet tram signal orchard"  # noqa: S105
_EXAMPLE_CREDENTIALS: Final[JsonDict] = {"email": "ada@example.com", "password": _EXAMPLE_PASSWORD}


class RegisterRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [_EXAMPLE_CREDENTIALS]})

    email: NormalizedEmail
    password: Password

    @field_validator("password")
    @classmethod
    def _password_policy(cls, password: str, info: ValidationInfo) -> str:
        problem = password_problem(password, str(info.data.get("email", "")))
        if problem is not None:
            raise PydanticCustomError("password_policy", problem)
        return password


class LoginRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [_EXAMPLE_CREDENTIALS]})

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
