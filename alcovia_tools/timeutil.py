"""Time helpers. Everything user-visible is rendered in IST (+05:30)."""
import re
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DMY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


def parse_aware(value: str) -> datetime:
    """Parse an ISO-8601 instant that carries an offset or Z. Raises ValueError."""
    dt = datetime.fromisoformat(value.strip())
    if dt.tzinfo is None:
        raise ValueError("no timezone")
    return dt


def to_ist_iso(dt: datetime) -> str:
    return dt.astimezone(IST).isoformat()


def is_date_only(value: str) -> bool:
    return bool(_DATE_ONLY.match(value.strip()))


def parse_record_date(value: str) -> date | None:
    """Dates inside the source data are ISO or dd/mm/yyyy (day first: '17/12/2026')."""
    value = value.strip()
    try:
        if _DATE_ONLY.match(value):
            return date.fromisoformat(value)
        m = _DMY.match(value)
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        pass
    return None
