"""Business-day and six-step schedule logic for US and Canadian holidays."""
from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def observed(day: date) -> set[date]:
    if day.weekday() == 5:
        return {day, day - timedelta(days=1)}
    if day.weekday() == 6:
        return {day, day + timedelta(days=1)}
    return {day}


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    day = date(year, month, 1)
    return day + timedelta(days=(weekday - day.weekday()) % 7 + (n - 1) * 7)


def last_weekday(year: int, month: int, weekday: int) -> date:
    next_month = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    day = next_month - timedelta(days=1)
    return day - timedelta(days=(day.weekday() - weekday) % 7)


def easter_sunday(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    d, e, f = b // 4, b % 4, (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def holidays(year: int) -> dict[date, str]:
    result: dict[date, str] = {}

    def add(day: date, name: str, observe: bool = True) -> None:
        for item in observed(day) if observe else {day}:
            result[item] = name

    add(date(year, 1, 1), "New Year's Day")
    add(nth_weekday(year, 1, 0, 3), "US Martin Luther King Jr. Day", False)
    add(nth_weekday(year, 2, 0, 3), "US Washington's Birthday", False)
    add(last_weekday(year, 5, 0), "US Memorial Day", False)
    add(date(year, 6, 19), "US Juneteenth")
    add(date(year, 7, 4), "US Independence Day")
    add(nth_weekday(year, 9, 0, 1), "US/Canada Labour Day", False)
    add(nth_weekday(year, 10, 0, 2), "US Columbus Day", False)
    add(date(year, 11, 11), "US Veterans Day / Canada Remembrance Day")
    add(nth_weekday(year, 11, 3, 4), "US Thanksgiving", False)
    add(date(year, 12, 25), "Christmas Day")
    easter = easter_sunday(year)
    add(easter - timedelta(days=2), "Canada Good Friday", False)
    add(easter + timedelta(days=1), "Canada Easter Monday", False)
    may_25 = date(year, 5, 25)
    add(may_25 - timedelta(days=may_25.weekday()), "Canada Victoria Day", False)
    add(date(year, 7, 1), "Canada Day")
    add(date(year, 9, 30), "Canada National Day for Truth and Reconciliation")
    add(nth_weekday(year, 10, 0, 2), "Canada Thanksgiving", False)
    add(date(year, 12, 26), "Canada Boxing Day")
    return result


def holiday_name(day: date) -> str | None:
    names = holidays(day.year)
    if day.month == 1 and day.day <= 2:
        names.update(holidays(day.year - 1))
    return names.get(day)


def is_business_day(day: date) -> bool:
    return day.weekday() < 5 and holiday_name(day) is None


def next_business_day(day: date) -> date:
    candidate = day + timedelta(days=1)
    while not is_business_day(candidate):
        candidate += timedelta(days=1)
    return candidate


def previous_business_day(day: date) -> date:
    candidate = day - timedelta(days=1)
    while not is_business_day(candidate):
        candidate -= timedelta(days=1)
    return candidate


def business_days(start: date, count: int) -> list[date]:
    days: list[date] = []
    candidate = start
    while len(days) < count:
        if is_business_day(candidate):
            days.append(candidate)
        candidate += timedelta(days=1)
    return days


def sequence_schedule(start: date, contact_id: str) -> list[datetime]:
    """Two different days and two different times in each of three calendar weeks."""
    seed = int(hashlib.sha256(contact_id.encode()).hexdigest()[:8], 16)
    monday = start - timedelta(days=start.weekday())
    remaining_this_week = [monday + timedelta(days=i) for i in range(7)]
    remaining_this_week = [day for day in remaining_this_week if day >= start and is_business_day(day)]
    if len(remaining_this_week) < 2:
        monday += timedelta(days=7)
    slots = [time(9, 10), time(11, 40), time(14, 20), time(16, 5)]
    result: list[datetime] = []
    for week in range(3):
        week_start = monday + timedelta(days=7 * week)
        days = [week_start + timedelta(days=i) for i in range(7)]
        days = [day for day in days if is_business_day(day) and (week or day >= start)]
        if len(days) < 2:
            raise ValueError(f"not enough business days in week {week_start}")
        first_index = (seed + week) % min(3, len(days) - 1)
        first_day = days[first_index]
        remaining = [day for day in days if day != first_day and day > first_day]
        if not remaining:
            remaining = [day for day in days if day != first_day]
        second_day = remaining[(seed // 7 + week) % len(remaining)]
        pair = sorted([first_day, second_day])
        for position, day in enumerate(pair):
            slot = slots[(seed + week * 2 + position) % len(slots)]
            result.append(datetime.combine(day, slot, ET))
    return sorted(result)


def meeting_cta(send_at: datetime) -> str:
    if send_at.weekday() in (0, 1):
        return "I can meet Thursday or Friday after 11 a.m. ET, or try another time that works for you."
    return "If you are interested, we can meet next week at a time that fits your availability."


def within_send_window(send_at: datetime) -> bool:
    local = send_at.astimezone(ET)
    return is_business_day(local.date()) and time(8, 0) <= local.time() <= time(20, 0)
