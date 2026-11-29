"""Fetch iCal (.ics) calendars and expand them into per-occurrence events (stdlib only).

Handles the common Google Calendar cases: all-day and timed events, time zones, and
recurring events (DAILY/WEEKLY/MONTHLY/YEARLY with INTERVAL, COUNT, UNTIL, BYDAY,
BYMONTHDAY, BYMONTH, EXDATE) plus edited/cancelled single occurrences (RECURRENCE-ID).
"""
import datetime as dt
import re
import urllib.request
from zoneinfo import ZoneInfo

DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def fetch(url):
    url = re.sub(r"^webcal://", "https://", url)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def _unescape(s):
    return s.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _parse_events(text):
    """-> list of {NAME: [(params, value), ...]} for each VEVENT."""
    text = re.sub(r"\r?\n[ \t]", "", text)
    events = []
    for block in text.split("BEGIN:VEVENT")[1:]:
        block = block.split("END:VEVENT")[0]
        props = {}
        for line in block.splitlines():
            if ":" not in line:
                continue
            head, value = line.split(":", 1)
            name, *plist = head.split(";")
            params = dict(p.split("=", 1) for p in plist if "=" in p)
            props.setdefault(name.upper(), []).append((params, value))
        events.append(props)
    return events


def _value(props, name):
    return props[name][0][1] if name in props else None


def _to_local(value, params, tz):
    """iCal value -> ('date', date) or ('dt', aware datetime in tz)."""
    value = value.strip()
    if params.get("VALUE") == "DATE" or len(value) == 8:
        return "date", dt.datetime.strptime(value[:8], "%Y%m%d").date()
    naive = dt.datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        return "dt", naive.replace(tzinfo=dt.timezone.utc).astimezone(tz)
    try:
        src = ZoneInfo(params["TZID"]) if "TZID" in params else tz
    except Exception:
        src = tz
    return "dt", naive.replace(tzinfo=src).astimezone(tz)


def _month_days(year, month, bymonthday, byday):
    """Dates in one month matching BYMONTHDAY (may be negative) or BYDAY (e.g. '2TU', '-1FR', 'MO')."""
    first = dt.date(year, month, 1)
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    last = (nxt - dt.timedelta(days=1)).day
    out = set()
    for n in bymonthday:
        day = n if n > 0 else last + 1 + n
        if 1 <= day <= last:
            out.add(dt.date(year, month, day))
    for spec in byday:
        m = re.fullmatch(r"([+-]?\d+)?([A-Z]{2})", spec)
        if not m:
            continue
        ordinal, wd = int(m.group(1) or 0), DAYS.index(m.group(2))
        days = [dt.date(year, month, d) for d in range(1, last + 1) if dt.date(year, month, d).weekday() == wd]
        if not ordinal:
            out.update(days)
        elif 0 < ordinal <= len(days):
            out.add(days[ordinal - 1])
        elif ordinal < 0 and -ordinal <= len(days):
            out.add(days[ordinal])
    return sorted(out)


def _occurrence_dates(start, rule, until_limit, tz):
    """Yield dates of a recurrence rule starting at `start` (a date), up to until_limit."""
    r = dict(p.split("=", 1) for p in rule.split(";") if "=" in p)
    freq, interval = r.get("FREQ"), int(r.get("INTERVAL", 1))
    count = int(r["COUNT"]) if "COUNT" in r else None
    limit = until_limit
    if "UNTIL" in r:
        kind, u = _to_local(r["UNTIL"], {}, tz)
        limit = min(limit, u.date() if kind == "dt" else u)
    byday = [x for x in r.get("BYDAY", "").split(",") if x]
    bymonthday = [int(x) for x in r.get("BYMONTHDAY", "").split(",") if x]
    bymonth = [int(x) for x in r.get("BYMONTH", "").split(",") if x]

    n = 0

    def emit(d):
        nonlocal n
        if d < start:
            return None
        n += 1
        return d

    if freq == "DAILY":
        d = start
        while d <= limit and (count is None or n < count):
            if not byday or DAYS[d.weekday()] in byday:
                if emit(d):
                    yield d
            d += dt.timedelta(days=interval)
    elif freq == "WEEKLY":
        wk = start - dt.timedelta(days=start.weekday())
        wanted = [DAYS.index(x[-2:]) for x in byday] or [start.weekday()]
        while wk <= limit and (count is None or n < count):
            for wd in sorted(wanted):
                d = wk + dt.timedelta(days=wd)
                if d <= limit and (count is None or n < count) and emit(d):
                    yield d
            wk += dt.timedelta(weeks=interval)
    elif freq in ("MONTHLY", "YEARLY"):
        months = bymonth or [start.month]
        if freq == "MONTHLY":
            y, m, step = start.year, start.month, interval
            while dt.date(y, m, 1) <= limit and (count is None or n < count):
                for d in _month_days(y, m, bymonthday or ([] if byday else [start.day]), byday):
                    if d <= limit and (count is None or n < count) and emit(d):
                        yield d
                m += step
                y += (m - 1) // 12
                m = (m - 1) % 12 + 1
        else:
            y = start.year
            while y <= limit.year and (count is None or n < count):
                for m in sorted(months):
                    for d in _month_days(y, m, bymonthday or ([] if byday else [start.day]), byday):
                        if d <= limit and (count is None or n < count) and emit(d):
                            yield d
                y += interval
    else:
        if start <= limit:
            yield start


def load_events(url, tz_name, win_start, win_end):
    """Fetch one calendar and return events overlapping [win_start, win_end] as
    [{s: 'YYYY-MM-DD', e: 'YYYY-MM-DD' (inclusive), t: '9:30 AM' or '', m: minutes or -1, n: title}]."""
    tz = ZoneInfo(tz_name)
    raw = _parse_events(fetch(url))
    overridden = set()  # (uid, original date) of edited/cancelled occurrences
    for p in raw:
        if "RECURRENCE-ID" in p:
            kind, rid = _to_local(p["RECURRENCE-ID"][0][1], p["RECURRENCE-ID"][0][0], tz)
            overridden.add((_value(p, "UID"), rid.date() if kind == "dt" else rid))

    out = []

    def add(kind, s, e, title):
        """s/e: date or aware datetime; e is the exclusive end."""
        if kind == "date":
            first, last, label, minutes = s, e - dt.timedelta(days=1), "", -1
        else:
            first = s.date()
            last = e.date() if e > s else first
            if e > s and e.time() == dt.time(0):
                last = e.date() - dt.timedelta(days=1)
            label = s.strftime("%-I:%M %p").replace(":00 ", " ")
            minutes = s.hour * 60 + s.minute
        last = max(first, last)
        if last < win_start or first > win_end:
            return
        out.append({"s": first.isoformat(), "e": last.isoformat(), "t": label, "m": minutes, "n": title})

    for p in raw:
        if "DTSTART" not in p or (_value(p, "STATUS") or "").upper() == "CANCELLED":
            continue
        kind, start = _to_local(p["DTSTART"][0][1], p["DTSTART"][0][0], tz)
        if "DTEND" in p:
            _, end = _to_local(p["DTEND"][0][1], p["DTEND"][0][0], tz)
        else:
            end = start + (dt.timedelta(days=1) if kind == "date" else dt.timedelta())
        length = end - start
        title = _unescape(_value(p, "SUMMARY") or "(no title)").strip()
        uid = _value(p, "UID")

        if "RRULE" not in p:
            add(kind, start, end, title)
            continue
        excluded = set()
        for params, v in p.get("EXDATE", []):
            for item in v.split(","):
                k, x = _to_local(item, params, tz)
                excluded.add(x.date() if k == "dt" else x)
        first_day = start.date() if kind == "dt" else start
        for d in _occurrence_dates(first_day, _value(p, "RRULE"), win_end, tz):
            if d in excluded or (uid, d) in overridden and "RECURRENCE-ID" not in p:
                continue
            if kind == "date":
                s = d
            else:
                s = dt.datetime.combine(d, start.timetz())
            add(kind, s, s + length, title)
    return out
