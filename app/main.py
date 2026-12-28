from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.errors import (
    AuthUnavailable,
    DebtAlreadyClosed,
    DebtClosed,
    DebtNotFound,
    InvalidDebtAmount,
    InvalidDueDate,
    InvalidRepaymentAmount,
    Unauthorized,
    auth_unavailable_response,
    debt_already_closed_response,
    debt_closed_response,
    debt_not_found_response,
    invalid_debt_amount_response,
    invalid_due_date_response,
    invalid_repayment_amount_response,
    unauthorized_response,
    validation_error_response,
)
from app.routers.auth import router as auth_router
from app.routers.debts import router as debts_router
from app.routers.me import router as me_router
from app.routers.notifications import router as notifications_router
from config import ApiSettings

app = FastAPI(title="Ladno")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ApiSettings().cors_origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_exception_handler(RequestValidationError, validation_error_response)
app.add_exception_handler(Unauthorized, unauthorized_response)
app.add_exception_handler(AuthUnavailable, auth_unavailable_response)
app.add_exception_handler(DebtNotFound, debt_not_found_response)
app.add_exception_handler(DebtClosed, debt_closed_response)
app.add_exception_handler(InvalidDueDate, invalid_due_date_response)
app.add_exception_handler(InvalidDebtAmount, invalid_debt_amount_response)
app.add_exception_handler(InvalidRepaymentAmount, invalid_repayment_amount_response)
app.add_exception_handler(DebtAlreadyClosed, debt_already_closed_response)
app.include_router(auth_router, prefix="/api/v1")
app.include_router(debts_router, prefix="/api/v1")
app.include_router(me_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
