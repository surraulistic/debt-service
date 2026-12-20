import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    MISSING,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    ValidationInfo,
    field_validator,
)

Direction = Literal["i_owe", "owed_to_me"]
CounterpartyName = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^[^\x00]+$")]
Money = Annotated[Decimal, Field(max_digits=12, decimal_places=2, allow_inf_nan=False)]


def validate_date_format(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Укажите дату в формате YYYY-MM-DD")
    return value


IsoDate = Annotated[date, BeforeValidator(validate_date_format)]


class DebtOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    due_date: IsoDate | None = None
    comment: str | None = Field(default=None, pattern=r"^[^\x00]*$")
    remind_enabled: StrictBool | None = None
    remind_days_before: list[Literal[0, 1, 2, 3, 7, 14, 30]] | None = None
    remind_time: str | None = Field(default=None, pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

    @field_validator("remind_days_before", mode="before")
    @classmethod
    def validate_intervals(cls, value: object) -> object:
        if isinstance(value, list) and any(type(day) is not int for day in value):
            raise ValueError("Интервалы задаются целым числом дней")
        return value


class DebtCreate(DebtOptions):
    direction: Direction
    counterparty_name: CounterpartyName
    amount: Money = Field(gt=0)


class DebtPatch(DebtOptions):
    direction: Direction | MISSING = MISSING
    counterparty_name: CounterpartyName | MISSING = MISSING
    initial_amount: Money | MISSING = MISSING


class DebtResponse(BaseModel):
    id: int
    direction: Direction
    counterparty_name: str
    initial_amount: str
    remaining_amount: str
    repaid_amount: str
    due_date: date | None
    comment: str | None
    status: Literal["active", "overdue", "closed"]
    overdue_days: int
    remind_enabled: bool | None
    remind_days_before: list[int] | None
    remind_time: str | None
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None


class RepaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    mode: Literal["partial", "full"] = "partial"
    amount: Money | None = None
    repayment_date: IsoDate
    note: str | None = Field(default=None, pattern=r"^[^\x00]*$")

    @field_validator("amount", mode="before")
    @classmethod
    def ignore_amount_for_full_repayment(cls, value: object, info: ValidationInfo) -> object:
        return None if info.data.get("mode") == "full" else value


class RepaymentResponse(BaseModel):
    id: int
    debt_id: int
    amount: str
    repayment_date: date
    note: str | None
    created_at: datetime


class RepaymentResultResponse(BaseModel):
    repayment: RepaymentResponse
    debt: DebtResponse


class DebtHistoryItem(BaseModel):
    id: str
    kind: Literal["debt_created", "repayment", "reminder_sent", "overdue"]
    title: str
    amount: str | None = None
    note: str | None = None
    event_date: date
    created_at: datetime


class DebtHistoryResponse(BaseModel):
    items: list[DebtHistoryItem]


class DebtListQuery(BaseModel):
    direction: Direction | None = None
    state: Literal["active", "closed"] | None = None
    status: Literal[
        "active", "closed", "overdue", "due_soon", "in_time", "no_due_date"
    ] | None = None
    search: str = Field(default="", pattern=r"^[^\x00]*$")
    sort: Literal[
        "due_date_asc", "due_date_desc", "created_desc", "amount_desc"
    ] = "due_date_asc"
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=2**63 - 1)


class DebtListResponse(BaseModel):
    total: int
    items: list[DebtResponse]


class DebtSummaryResponse(BaseModel):
    direction: Direction
    total_remaining: str
    active_count: int
    overdue_count: int
    closed_count: int
