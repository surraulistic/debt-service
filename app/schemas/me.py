from datetime import time
from typing import Annotated, Literal
from zoneinfo import available_timezones

from pydantic import MISSING, BaseModel, ConfigDict, Field, StrictBool, field_validator

Theme = Literal["light", "dark", "system"]
ReminderDays = list[Literal[0, 1, 2, 3, 7, 14, 30]]
Clock = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
TimezoneName = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[^\x00]+$")]
TIMEZONES = frozenset(available_timezones())


class UserSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    theme: Theme
    due_reminders_enabled: bool
    remind_days_before: ReminderDays
    remind_time: Clock
    push_enabled: bool
    email_enabled: bool
    quiet_hours_enabled: bool
    quiet_hours_start: Clock
    quiet_hours_end: Clock
    timezone: str

    @field_validator("remind_time", "quiet_hours_start", "quiet_hours_end", mode="before")
    @classmethod
    def format_clock(cls, value: object) -> object:
        return value.strftime("%H:%M") if isinstance(value, time) else value


class UserSettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: Theme | MISSING = MISSING
    due_reminders_enabled: StrictBool | MISSING = MISSING
    remind_days_before: ReminderDays | MISSING = MISSING
    remind_time: Clock | MISSING = MISSING
    push_enabled: StrictBool | MISSING = MISSING
    email_enabled: StrictBool | MISSING = MISSING
    quiet_hours_enabled: StrictBool | MISSING = MISSING
    quiet_hours_start: Clock | MISSING = MISSING
    quiet_hours_end: Clock | MISSING = MISSING
    timezone: TimezoneName | MISSING = MISSING

    @field_validator("remind_days_before", mode="before")
    @classmethod
    def validate_intervals(cls, value: object) -> object:
        if isinstance(value, list) and any(type(day) is not int for day in value):
            raise ValueError("Интервалы задаются целым числом дней")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        if value not in TIMEZONES:
            raise ValueError("Укажите существующий часовой пояс IANA")
        return value
