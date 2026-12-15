from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.schemas.errors import ErrorDetail, ErrorResponse

FIELD_MESSAGES = {
    "name": "Укажите имя длиной от 1 до 100 символов",
    "email": "Укажите корректный email",
    "password": "Укажите пароль длиной от 8 до 128 символов с буквой и цифрой",
    "refresh_token": "Укажите refresh-токен",
}


async def validation_error_response(
    _request: Request, error: RequestValidationError
) -> JSONResponse:
    details = []
    for issue in error.errors():
        field = ".".join(str(part) for part in issue["loc"][1:]) or "body"
        if issue["type"] == "json_invalid":
            details.append(
                ErrorDetail(field="body", reason="Отправьте корректный JSON")
            )
        else:
            details.append(
                ErrorDetail(
                    field=field, reason=FIELD_MESSAGES.get(field, "Проверьте значение")
                )
            )

    body = ErrorResponse(
        code="validation_error",
        message="Проверьте правильность заполнения полей",
        details=details,
    )
    return JSONResponse(status_code=422, content=body.model_dump())
