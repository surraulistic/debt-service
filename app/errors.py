from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.schemas.errors import ErrorDetail, ErrorResponse

FIELD_MESSAGES = {
    "debt_id": "Укажите корректный идентификатор долга",
    "direction": "Укажите направление долга",
    "counterparty_name": "Укажите имя длиной от 1 до 120 символов",
    "amount": "Укажите положительную сумму до 9 999 999 999,99 с точностью до копеек",
    "initial_amount": "Укажите сумму до 9 999 999 999,99 с точностью до копеек",
    "due_date": "Укажите дату в формате YYYY-MM-DD",
    "repayment_date": "Укажите дату возврата в формате YYYY-MM-DD",
    "mode": "Выберите частичный или полный возврат",
    "remind_enabled": "Укажите, нужны ли напоминания",
    "remind_time": "Укажите время в формате HH:MM",
    "remind_days_before": "Допустимые интервалы в днях: 0, 1, 2, 3, 7, 14, 30",
    "name": "Укажите имя длиной от 1 до 100 символов",
    "email": "Укажите корректный email",
    "password": "Укажите пароль длиной от 8 до 128 символов с буквой и цифрой",
    "current_password": "Укажите текущий пароль",
    "new_password": "Укажите новый пароль длиной от 8 до 128 символов с буквой и цифрой",
    "refresh_token": "Укажите refresh-токен",
}


class Unauthorized(Exception):
    pass


class AuthUnavailable(Exception):
    pass


class DebtNotFound(Exception):
    pass


class DebtClosed(Exception):
    pass


class InvalidDueDate(Exception):
    pass


class InvalidDebtAmount(Exception):
    pass


class InvalidRepaymentAmount(Exception):
    pass


class DebtAlreadyClosed(Exception):
    pass


async def invalid_repayment_amount_response(
    _request: Request, _error: InvalidRepaymentAmount
) -> JSONResponse:
    body = ErrorResponse(
        code="invalid_repayment_amount",
        message="Сумма частичного возврата должна быть больше нуля и меньше остатка",
    )
    return JSONResponse(status_code=400, content=body.model_dump())


async def debt_already_closed_response(
    _request: Request, _error: DebtAlreadyClosed
) -> JSONResponse:
    body = ErrorResponse(code="debt_already_closed", message="Долг уже закрыт")
    return JSONResponse(status_code=409, content=body.model_dump())


async def debt_closed_response(_request: Request, _error: DebtClosed) -> JSONResponse:
    body = ErrorResponse(code="debt_closed", message="Закрытый долг нельзя редактировать")
    return JSONResponse(status_code=409, content=body.model_dump())


async def invalid_due_date_response(
    _request: Request, _error: InvalidDueDate
) -> JSONResponse:
    reason = "Дата возврата не может быть раньше даты открытия долга"
    body = ErrorResponse(
        code="validation_error",
        message=reason,
        details=[ErrorDetail(field="due_date", reason=reason)],
    )
    return JSONResponse(status_code=422, content=body.model_dump())


async def invalid_debt_amount_response(
    _request: Request, _error: InvalidDebtAmount
) -> JSONResponse:
    body = ErrorResponse(
        code="invalid_amount",
        message="Сумма должна быть больше нуля и не меньше уже возвращённой",
    )
    return JSONResponse(status_code=400, content=body.model_dump())


async def debt_not_found_response(
    _request: Request, _error: DebtNotFound
) -> JSONResponse:
    body = ErrorResponse(code="debt_not_found", message="Долг не найден")
    return JSONResponse(status_code=404, content=body.model_dump())


async def unauthorized_response(_request: Request, _error: Unauthorized) -> JSONResponse:
    body = ErrorResponse(code="unauthorized", message="Войдите в аккаунт")
    return JSONResponse(
        status_code=401,
        content=body.model_dump(),
        headers={"WWW-Authenticate": "Bearer"},
    )


async def auth_unavailable_response(_request: Request, _error: AuthUnavailable) -> JSONResponse:
    body = ErrorResponse(code="auth_unavailable", message="Авторизация временно недоступна")
    return JSONResponse(status_code=500, content=body.model_dump())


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
                    field=field,
                    reason=FIELD_MESSAGES.get(field.split(".")[0], "Проверьте значение"),
                )
            )

    body = ErrorResponse(
        code="validation_error",
        message="Проверьте правильность заполнения полей",
        details=details,
    )
    return JSONResponse(status_code=422, content=body.model_dump())
