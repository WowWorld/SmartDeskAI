"""时间工具。库内存 UTC，对外按北京时间切分自然日。"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

BEIJING = timezone(timedelta(hours=8))  # 中国不实行夏令时，固定偏移即可，不依赖系统时区库


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_iso() -> str:
    return iso(now())


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def today() -> date:
    return now().astimezone(BEIJING).date()


def local_date(value: str) -> date:
    return parse(value).astimezone(BEIJING).date()


def day_range(day: date) -> tuple[str, str]:
    """北京时间某自然日对应的 UTC 半开区间。"""
    start = datetime(day.year, day.month, day.day, tzinfo=BEIJING)
    return iso(start), iso(start + timedelta(days=1))


def cn_date(value: str) -> str:
    d = local_date(value)
    return f"{d.month} 月 {d.day} 日"


def cn_time(value: str) -> str:
    d = parse(value).astimezone(BEIJING)
    return f"{d.month} 月 {d.day} 日 {d:%H:%M}"
