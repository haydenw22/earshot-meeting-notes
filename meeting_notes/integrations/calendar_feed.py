"""Read meetings from a calendar's private iCal (ICS) link.

Google Calendar ("Secret address in iCal format"), Outlook ("Publish a
calendar", the ICS link) and iCloud ("Public Calendar") all publish one. It's
read-only and needs no sign-in, no OAuth app and no server: Earshot fetches it
straight from this computer, and nothing is ever written back.

Standard library only. The packaged Mac app takes code-only updates that can't
add third-party packages, so recurrence and time zones are handled here:
- RRULE: DAILY, WEEKLY, MONTHLY and YEARLY with INTERVAL, COUNT, UNTIL, BYDAY
  (including ordinals like 2TU or -1FR), BYMONTHDAY, BYMONTH, BYSETPOS and
  WKST. That covers what calendar apps write for meetings. Sub-daily rules
  (BYHOUR and friends) are ignored rather than guessed at.
- EXDATE, RDATE and RECURRENCE-ID (a moved or cancelled occurrence).
- Time zones: the system's tz database when there is one (macOS), otherwise
  the VTIMEZONE definitions the feed carries (Windows has no tz database for
  Python, and Outlook names zones like "AUS Eastern Standard Time" anyway).
  Floating times are the computer's local time.

Only the next couple of days matter (which meeting is on now), so parsing
expands occurrences inside a window and nothing more.
"""
from __future__ import annotations

import calendar as _calmod
import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Iterator, Optional
from urllib.parse import urlparse

import httpx

UTC = dt.timezone.utc
MAX_FEED_BYTES = 40 * 1024 * 1024
LONG_EVENT = dt.timedelta(hours=6)     # longer than this is a block of time, not a meeting
EARLY = dt.timedelta(minutes=10)       # offer a meeting this long before it starts
_MAX_PERIODS = 100_000                 # safety stop for a rule that never matches

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DT = re.compile(r"^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?$")
_DUR = re.compile(r"^([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
_WD = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}

# Windows zone names, for feeds that use one without a VTIMEZONE (rare: Outlook
# includes the definition). Only consulted when the system has a tz database.
_WINDOWS_ZONES = {
    "aus eastern standard time": "Australia/Sydney",
    "e. australia standard time": "Australia/Brisbane",
    "cen. australia standard time": "Australia/Adelaide",
    "aus central standard time": "Australia/Darwin",
    "w. australia standard time": "Australia/Perth",
    "tasmania standard time": "Australia/Hobart",
    "new zealand standard time": "Pacific/Auckland",
    "gmt standard time": "Europe/London",
    "greenwich standard time": "Atlantic/Reykjavik",
    "w. europe standard time": "Europe/Berlin",
    "romance standard time": "Europe/Paris",
    "central europe standard time": "Europe/Budapest",
    "central european standard time": "Europe/Warsaw",
    "fle standard time": "Europe/Kiev",
    "e. europe standard time": "Europe/Chisinau",
    "eastern standard time": "America/New_York",
    "central standard time": "America/Chicago",
    "mountain standard time": "America/Denver",
    "us mountain standard time": "America/Phoenix",
    "pacific standard time": "America/Los_Angeles",
    "alaskan standard time": "America/Anchorage",
    "hawaiian standard time": "Pacific/Honolulu",
    "india standard time": "Asia/Kolkata",
    "singapore standard time": "Asia/Singapore",
    "china standard time": "Asia/Shanghai",
    "tokyo standard time": "Asia/Tokyo",
    "korea standard time": "Asia/Seoul",
    "south africa standard time": "Africa/Johannesburg",
    "utc": "UTC",
    "coordinated universal time": "UTC",
}


class CalendarError(RuntimeError):
    pass


# =================================================================== fetch ===

def normalize_url(url: str) -> str:
    s = (url or "").strip()
    if not s:
        raise CalendarError("Paste your calendar's private iCal link.")
    low = s.lower()
    if low.startswith("webcal://"):
        s = "https://" + s[len("webcal://"):]
    elif low.startswith("webcals://"):
        s = "https://" + s[len("webcals://"):]
    try:
        u = urlparse(s)
    except ValueError:
        u = None
    if u is None or u.scheme not in ("http", "https") or not u.hostname:
        raise CalendarError("That isn't a calendar link. It should start with https:// or webcal://")
    return s


def host_of(url: str) -> str:
    try:
        return (urlparse(normalize_url(url)).hostname or "").lower()
    except CalendarError:
        return ""


def fetch(url: str, *, transport: Optional[httpx.BaseTransport] = None,
          timeout: float = 20.0) -> str:
    url = normalize_url(url)
    buf = bytearray()
    try:
        with httpx.Client(transport=transport, timeout=timeout, follow_redirects=True) as c:
            with c.stream("GET", url, headers={"Accept": "text/calendar, */*;q=0.5"}) as r:
                if r.status_code in (401, 403):
                    raise CalendarError(
                        "The calendar refused that link. It may be private, or it was reset: "
                        "copy the secret iCal address again.")
                if r.status_code in (404, 410):
                    raise CalendarError(
                        "Nothing was found at that link. If the address was reset, copy the "
                        "new one.")
                if r.status_code >= 400:
                    raise CalendarError(f"The calendar link returned an error ({r.status_code}).")
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) > MAX_FEED_BYTES:
                        raise CalendarError("That calendar is too large to read (over 40 MB).")
    except httpx.HTTPError as e:
        raise CalendarError(f"Couldn't reach the calendar: {e}") from e
    text = bytes(buf).decode("utf-8", errors="replace").lstrip("﻿")
    if "BEGIN:VCALENDAR" not in text[:4096].upper():
        raise CalendarError(
            "That link didn't return a calendar. Copy the private iCal (.ics) address, "
            "not the calendar's web page.")
    return text


# ================================================================= parsing ===

def _unfold(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        elif raw.strip():
            lines.append(raw)
    return lines


def _split_unquoted(s: str, sep: str) -> list[str]:
    out, cur, inq = [], [], False
    for ch in s:
        if ch == '"':
            inq = not inq
            cur.append(ch)
        elif ch == sep and not inq:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def _parse_line(line: str):
    inq = False
    for i, ch in enumerate(line):
        if ch == '"':
            inq = not inq
        elif ch == ":" and not inq:
            head, value = line[:i], line[i + 1:]
            break
    else:
        return None
    parts = _split_unquoted(head, ";")
    params = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
                v = v[1:-1]
            params[k.strip().upper()] = v
    return parts[0].strip().upper(), params, value


def _text(value: str) -> str:
    return re.sub(r"\\([\\;,nN])", lambda m: "\n" if m.group(1) in "nN" else m.group(1),
                  value or "").strip()


@dataclass
class _Comp:
    kind: str
    props: list = field(default_factory=list)      # (name, params, value)
    children: list = field(default_factory=list)

    def get(self, name: str):
        for p in self.props:
            if p[0] == name:
                return p
        return None

    def value(self, name: str) -> str:
        p = self.get(name)
        return p[2] if p else ""

    def all(self, name: str) -> list:
        return [p for p in self.props if p[0] == name]


def _components(lines: list[str]) -> list[_Comp]:
    roots: list[_Comp] = []
    stack: list[_Comp] = []
    for line in lines:
        parsed = _parse_line(line)
        if not parsed:
            continue
        name, params, value = parsed
        if name == "BEGIN":
            c = _Comp(value.strip().upper())
            (stack[-1].children if stack else roots).append(c)
            stack.append(c)
        elif name == "END":
            kind = value.strip().upper()
            while stack:
                if stack.pop().kind == kind:
                    break
        elif stack:
            stack[-1].props.append((name, params, value))
    return roots


# ============================================================== recurrence ===

@dataclass
class Rule:
    freq: str
    interval: int = 1
    count: Optional[int] = None
    until: str = ""                    # raw UNTIL value; resolved by the caller
    byday: list = field(default_factory=list)       # [(ordinal or None, weekday)]
    bymonthday: list = field(default_factory=list)
    bymonth: list = field(default_factory=list)
    bysetpos: list = field(default_factory=list)
    wkst: int = 0


def _ints(v: str) -> list[int]:
    return [int(x) for x in v.split(",") if re.fullmatch(r"[+-]?\d+", x.strip())]


def parse_rrule(value: str) -> Optional[Rule]:
    parts = {}
    for kv in (value or "").split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            parts[k.strip().upper()] = v.strip()
    freq = parts.get("FREQ", "").upper()
    if freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY"):
        return None
    rule = Rule(freq=freq)
    try:
        rule.interval = max(1, int(parts.get("INTERVAL") or 1))
    except ValueError:
        rule.interval = 1
    if parts.get("COUNT"):
        try:
            rule.count = max(1, int(parts["COUNT"]))
        except ValueError:
            pass
    rule.until = parts.get("UNTIL", "")
    for tok in parts.get("BYDAY", "").split(","):
        m = re.fullmatch(r"([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)", tok.strip().upper())
        if m:
            rule.byday.append((int(m.group(1)) if m.group(1) else None, _WD[m.group(2)]))
    rule.bymonthday = [d for d in _ints(parts.get("BYMONTHDAY", "")) if d and -31 <= d <= 31]
    rule.bymonth = [mo for mo in _ints(parts.get("BYMONTH", "")) if 1 <= mo <= 12]
    rule.bysetpos = [p for p in _ints(parts.get("BYSETPOS", "")) if p]
    rule.wkst = _WD.get(parts.get("WKST", "MO").upper(), 0)
    return rule


def _month_days(y: int, mo: int, rule: Rule, default_day: int) -> list[dt.date]:
    ndays = _calmod.monthrange(y, mo)[1]
    md = None
    if rule.bymonthday:
        md = set()
        for v in rule.bymonthday:
            day = v if v > 0 else ndays + v + 1
            if 1 <= day <= ndays:
                md.add(day)
    bd = None
    if rule.byday:
        bd = set()
        first_wd = dt.date(y, mo, 1).weekday()
        for ordn, wd in rule.byday:
            days = list(range(1 + (wd - first_wd) % 7, ndays + 1, 7))
            if ordn is None:
                bd.update(days)
            else:
                idx = ordn - 1 if ordn > 0 else ordn
                if -len(days) <= idx < len(days):
                    bd.add(days[idx])
    if md is None and bd is None:
        days = {default_day} if default_day <= ndays else set()
    elif md is None:
        days = bd
    elif bd is None:
        days = md
    else:
        days = md & bd
    return [dt.date(y, mo, d) for d in sorted(days)]


def _year_days_byday(y: int, byday: list) -> list[dt.date]:
    out = set()
    jan1 = dt.date(y, 1, 1)
    ndays = 366 if _calmod.isleap(y) else 365
    for ordn, wd in byday:
        days = [jan1 + dt.timedelta(days=i) for i in range((wd - jan1.weekday()) % 7, ndays, 7)]
        if ordn is None:
            out.update(days)
        else:
            idx = ordn - 1 if ordn > 0 else ordn
            if -len(days) <= idx < len(days):
                out.add(days[idx])
    return sorted(out)


def _period(sd: dt.date, rule: Rule, k: int) -> tuple[dt.date, list[dt.date]]:
    """(first day of period k, the candidate dates in it, sorted)."""
    if rule.freq == "DAILY":
        d = sd + dt.timedelta(days=k * rule.interval)
        ok = ((not rule.bymonth or d.month in rule.bymonth)
              and (not rule.byday or d.weekday() in {wd for _, wd in rule.byday})
              and (not rule.bymonthday or d in _month_days(d.year, d.month, Rule(
                  "MONTHLY", bymonthday=rule.bymonthday), d.day)))
        return d, ([d] if ok else [])
    if rule.freq == "WEEKLY":
        ws = sd - dt.timedelta(days=(sd.weekday() - rule.wkst) % 7) \
            + dt.timedelta(weeks=k * rule.interval)
        wds = {wd for _, wd in rule.byday} or {sd.weekday()}
        days = [ws + dt.timedelta(days=i) for i in range(7)]
        return ws, [d for d in days if d.weekday() in wds
                    and (not rule.bymonth or d.month in rule.bymonth)]
    if rule.freq == "MONTHLY":
        mi = sd.year * 12 + (sd.month - 1) + k * rule.interval
        y, mo = divmod(mi, 12)
        mo += 1
        if y > 9998:
            return dt.date.max, []
        first = dt.date(y, mo, 1)
        if rule.bymonth and mo not in rule.bymonth:
            return first, []
        return first, _month_days(y, mo, rule, sd.day)
    # YEARLY
    y = sd.year + k * rule.interval
    if y > 9998:
        return dt.date.max, []
    first = dt.date(y, 1, 1)
    if rule.byday and not rule.bymonth and not rule.bymonthday:
        return first, _year_days_byday(y, rule.byday)
    out: list[dt.date] = []
    for mo in (rule.bymonth or [sd.month]):
        out += _month_days(y, mo, rule, sd.day)
    return first, sorted(out)


def _periods_between(sd: dt.date, target: dt.date, rule: Rule) -> int:
    if rule.freq == "DAILY":
        return (target - sd).days // rule.interval
    if rule.freq == "WEEKLY":
        return (target - sd).days // (7 * rule.interval)
    if rule.freq == "MONTHLY":
        return ((target.year * 12 + target.month) - (sd.year * 12 + sd.month)) // rule.interval
    return (target.year - sd.year) // rule.interval


def iter_rrule(start: dt.datetime, rule: Rule, *, skip_to: Optional[dt.datetime] = None,
               stop_after: Optional[dt.datetime] = None) -> Iterator[dt.datetime]:
    """Occurrences of `rule` from `start`, in order, as naive wall-clock times.

    DTSTART is always the first occurrence (RFC 5545). `skip_to` jumps over
    whole periods that end before it (only without COUNT, which needs every
    occurrence counted). Stops after COUNT, or once a period begins after
    `stop_after`; UNTIL is the caller's, since it may be in UTC."""
    yield start
    n = 1
    if rule.count is not None and n >= rule.count:
        return
    sd = start.date()
    tod = start.time()
    k0 = 0
    if skip_to is not None and rule.count is None and skip_to.date() > sd:
        k0 = max(0, _periods_between(sd, skip_to.date(), rule) - 1)
    for k in range(k0, k0 + _MAX_PERIODS):
        first, days = _period(sd, rule, k)
        if stop_after is not None and first > stop_after.date():
            return
        if rule.bysetpos and days:
            picked = set()
            for p in rule.bysetpos:
                if -len(days) <= (p - 1 if p > 0 else p) < len(days):
                    picked.add(days[p - 1 if p > 0 else p])
            days = sorted(picked)
        for d in days:
            occ = dt.datetime.combine(d, tod)
            if occ <= start:
                continue
            yield occ
            n += 1
            if rule.count is not None and n >= rule.count:
                return


# ============================================================== time zones ===

def _offset(value: str) -> Optional[dt.timedelta]:
    m = re.fullmatch(r"([+-])(\d{2})(\d{2})(\d{2})?", (value or "").strip())
    if not m:
        return None
    secs = int(m.group(2)) * 3600 + int(m.group(3)) * 60 + int(m.group(4) or 0)
    return dt.timedelta(seconds=-secs if m.group(1) == "-" else secs)


def _naive(value: str) -> Optional[dt.datetime]:
    m = _DT.match((value or "").strip())
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        if m.group(4) is None:
            return dt.datetime(y, mo, d)
        return dt.datetime(y, mo, d, int(m.group(4)), int(m.group(5)), int(m.group(6) or 0))
    except ValueError:
        return None


@dataclass
class _TzRule:
    is_dst: bool
    start: dt.datetime
    off_from: dt.timedelta
    off_to: dt.timedelta
    rule: Optional[Rule]
    rdates: list
    name: str


class IcsTimezone(dt.tzinfo):
    """A tzinfo built from a feed's VTIMEZONE (STANDARD/DAYLIGHT rules)."""

    def __init__(self, tzid: str, rules: list[_TzRule]):
        self._tzid = tzid
        self._rules = sorted(rules, key=lambda r: r.start)
        std = [r for r in self._rules if not r.is_dst]
        self._std = (std or self._rules)[0].off_to if self._rules else dt.timedelta(0)
        self._cache: dict[int, list] = {}

    def __repr__(self) -> str:
        return f"IcsTimezone({self._tzid!r})"

    def _transitions(self, year: int) -> list:
        """(onset in the old offset's wall time, off_from, off_to, name), sorted,
        for the years either side of `year`."""
        if year in self._cache:
            return self._cache[year]
        lo, hi = dt.datetime(max(1, year - 1), 1, 1), dt.datetime(min(9998, year + 2), 1, 1)
        out = []
        for r in self._rules:
            starts = []
            if r.rule is not None:
                until = None
                if r.rule.until:
                    u = _naive(r.rule.until)
                    if u is not None:
                        until = u + r.off_from if r.rule.until.strip().endswith("Z") else u
                for occ in iter_rrule(r.start, r.rule, skip_to=lo, stop_after=hi):
                    if until is not None and occ > until:
                        break
                    if occ >= hi:
                        break
                    starts.append(occ)
            else:
                starts.append(r.start)
            starts += r.rdates
            for s in starts:
                if s < hi:
                    out.append((s, r.off_from, r.off_to, r.name))
        out.sort(key=lambda t: t[0])
        if len(self._cache) > 64:
            self._cache.clear()
        self._cache[year] = out
        return out

    def _fallback(self) -> tuple[dt.timedelta, str]:
        if not self._rules:
            return dt.timedelta(0), ""
        return self._rules[0].off_from, self._rules[0].name

    def _at_wall(self, naive: dt.datetime) -> tuple[dt.timedelta, str]:
        cur = None
        for onset, _from, to, name in self._transitions(naive.year):
            if onset <= naive:
                cur = (to, name)
            else:
                break
        return cur or self._fallback()

    def utcoffset(self, d):
        if d is None:
            return self._std
        return self._at_wall(d.replace(tzinfo=None))[0]

    def dst(self, d):
        if d is None:
            return dt.timedelta(0)
        return self.utcoffset(d) - self._std

    def tzname(self, d):
        if d is None:
            return self._tzid
        return self._at_wall(d.replace(tzinfo=None))[1] or self._tzid

    def fromutc(self, d):
        utc = d.replace(tzinfo=None)
        cur = None
        for onset, off_from, to, _name in self._transitions(utc.year):
            if onset - off_from <= utc:
                cur = to
            else:
                break
        if cur is None:
            cur = self._fallback()[0]
        return (utc + cur).replace(tzinfo=self)


def _vtimezone(comp: _Comp) -> Optional[IcsTimezone]:
    tzid = comp.value("TZID").strip()
    if not tzid:
        return None
    rules = []
    for child in comp.children:
        if child.kind not in ("STANDARD", "DAYLIGHT"):
            continue
        start = _naive(child.value("DTSTART"))
        off_from = _offset(child.value("TZOFFSETFROM"))
        off_to = _offset(child.value("TZOFFSETTO"))
        if start is None or off_to is None:
            continue
        if off_from is None:
            off_from = off_to
        rrule = parse_rrule(child.value("RRULE")) if child.get("RRULE") else None
        rdates = []
        for _n, _p, v in child.all("RDATE"):
            for part in v.split(","):
                nd = _naive(part)
                if nd is not None:
                    rdates.append(nd)
        rules.append(_TzRule(child.kind == "DAYLIGHT", start, off_from, off_to, rrule, rdates,
                             _text(child.value("TZNAME"))))
    return IcsTimezone(tzid, rules) if rules else None


def _system_zone(name: str):
    try:
        import zoneinfo
        return zoneinfo.ZoneInfo(name)
    except Exception:  # unknown name, no tz database (Windows), bad path...
        return None


def resolve_tz(tzid: str, tzmap: dict):
    """tzinfo for a TZID, or None for "the computer's local time"."""
    raw = (tzid or "").strip().strip('"')
    if not raw:
        return None
    names = [raw.lstrip("/")]
    if "/" in names[0]:  # e.g. /mozilla.org/20050126_1/America/New_York
        segs = names[0].split("/")
        names.append("/".join(segs[-2:]))
        names.append("/".join(segs[-3:]))
    for n in names:
        z = _system_zone(n)
        if z is not None:
            return z
    if raw in tzmap:
        return tzmap[raw]
    mapped = _WINDOWS_ZONES.get(raw.lower())
    if mapped:
        z = _system_zone(mapped)
        if z is not None:
            return z
    return None


def _aware(naive: dt.datetime, tz) -> dt.datetime:
    if tz is None:
        try:
            return naive.astimezone()  # the computer's local time, DST included
        except (OverflowError, OSError, ValueError):
            return naive.replace(tzinfo=UTC)
    return naive.replace(tzinfo=tz)


def _wall(aware: dt.datetime, tz) -> dt.datetime:
    try:
        return (aware.astimezone(tz) if tz is not None else aware.astimezone()).replace(tzinfo=None)
    except (OverflowError, OSError, ValueError):
        return aware.replace(tzinfo=None)


# ================================================================== events ===

@dataclass
class Event:
    uid: str
    title: str
    start: dt.datetime            # timezone-aware
    end: dt.datetime              # timezone-aware
    attendees: list = field(default_factory=list)
    location: str = ""
    calendar: str = ""
    busy: bool = True

    @property
    def key(self) -> str:
        return f"{self.uid}|{self.start.astimezone(UTC).isoformat()}"

    def to_json(self) -> dict:
        return {"uid": self.uid, "title": self.title, "start": self.start.isoformat(),
                "end": self.end.isoformat(), "calendar": self.calendar}

    def time_range(self) -> str:
        return time_range(self.start, self.end)


def clock(t: dt.datetime) -> str:
    t = t.astimezone()
    return f"{t.hour % 12 or 12}:{t.minute:02d} {'am' if t.hour < 12 else 'pm'}"


def time_range(start: dt.datetime, end: dt.datetime) -> str:
    a, b = clock(start), clock(end)
    if a[-2:] == b[-2:]:
        return f"{a[:-3]}-{b}"
    return f"{a}-{b}"


@dataclass
class _Raw:
    uid: str
    title: str
    start: Optional[dt.datetime]  # naive wall time in tz
    tz: object
    is_date: bool
    end: Optional[dt.datetime]    # aware
    duration: Optional[dt.timedelta]
    rule: Optional[Rule]
    rdates: list
    exdates: set                  # UTC timestamps (int)
    recurrence_id: Optional[int]  # UTC timestamp
    cancelled: bool
    busy: bool
    attendees: list
    owner_declined: bool
    location: str


def _parse_time(value: str, params: dict, tzmap: dict, default_tz):
    """(naive datetime or date, tzinfo-or-None, is_date) or None."""
    v = (value or "").strip()
    m = _DT.match(v)
    if not m:
        return None
    try:
        if params.get("VALUE", "").upper() == "DATE" or m.group(4) is None:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))), None, True
        naive = dt.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                            int(m.group(4)), int(m.group(5)), int(m.group(6) or 0))
    except ValueError:
        return None
    if m.group(7):
        return naive, UTC, False
    if params.get("TZID"):
        tz = resolve_tz(params["TZID"], tzmap)
        return naive, (tz if tz is not None else default_tz), False
    return naive, default_tz, False


def _duration(value: str) -> Optional[dt.timedelta]:
    m = _DUR.match((value or "").strip().upper())
    if not m:
        return None
    w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
    td = dt.timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)
    return -td if m.group(1) == "-" else td


def _email(value: str) -> str:
    v = (value or "").strip()
    if v.lower().startswith("mailto:"):
        v = v[7:]
    return v.strip()


def _display_name(cn: str, email: str) -> str:
    """A person's name for the attendees field, which is comma-separated: so
    "Smith, Jane" becomes "Jane Smith", and a bare address like
    jane.smith@acme.com becomes "Jane Smith"."""
    cn = (cn or "").strip()
    if cn and "@" not in cn:
        if "," in cn:
            last, _, first = cn.partition(",")
            cn = f"{first.strip()} {last.strip()}".strip()
        return re.sub(r"[,;]+", " ", cn).strip()
    local = (email or cn).split("@")[0]
    if re.search(r"[._-]", local):
        words = [w for w in re.split(r"[._-]+", local) if w and not w.isdigit()]
        if words:
            return " ".join(w[:1].upper() + w[1:] for w in words)
    return email or cn


def _skip_address(email: str) -> bool:
    e = email.lower()
    return e.endswith("resource.calendar.google.com") or e.endswith("group.calendar.google.com") \
        or e.endswith("group.v.calendar.google.com")


def _people(comp: _Comp, owner: str) -> tuple[list, bool]:
    names, seen = [], set()
    owner_declined = False
    for _n, params, value in comp.all("ATTENDEE"):
        email = _email(value)
        partstat = params.get("PARTSTAT", "").upper()
        if owner and email.lower() == owner.lower():
            # the calendar's owner is the person recording: "Me" in the transcript
            owner_declined = owner_declined or partstat == "DECLINED"
            continue
        if params.get("CUTYPE", "").upper() in ("ROOM", "RESOURCE"):
            continue
        if partstat == "DECLINED" or params.get("ROLE", "").upper() == "NON-PARTICIPANT":
            continue
        if _skip_address(email):
            continue
        name = _display_name(params.get("CN", ""), email)
        key = (email or name).lower()
        if name and key not in seen:
            seen.add(key)
            names.append(name)
    org = comp.get("ORGANIZER")
    if org and names:
        email = _email(org[2])
        if email and email.lower() not in seen and not _skip_address(email) \
                and email.lower() != (owner or "").lower():
            names.insert(0, _display_name(org[1].get("CN", ""), email))
    return names, owner_declined


def _stamp(value: str, params: dict, tzmap: dict, default_tz) -> Optional[int]:
    parsed = _parse_time(value, params, tzmap, default_tz)
    if not parsed or parsed[2]:
        return None
    return int(_aware(parsed[0], parsed[1]).timestamp())


def _raw_event(c: _Comp, tzmap: dict, default_tz, owner: str) -> Optional[_Raw]:
    st = c.get("DTSTART")
    if not st:
        return None
    parsed = _parse_time(st[2], st[1], tzmap, default_tz)
    if not parsed:
        return None
    start, tz, is_date = parsed
    end = None
    duration = None
    en = c.get("DTEND")
    if en and not is_date:
        p_end = _parse_time(en[2], en[1], tzmap, default_tz)
        if p_end and not p_end[2]:
            end = _aware(p_end[0], p_end[1])
    if end is None and c.get("DURATION"):
        duration = _duration(c.value("DURATION"))
    rule = parse_rrule(c.value("RRULE")) if c.get("RRULE") else None
    rdates = []
    for _n, params, value in c.all("RDATE"):
        for part in value.split(","):
            p = _parse_time(part, params, tzmap, default_tz)
            if p and not p[2]:
                rdates.append(_aware(p[0], p[1]))
    exdates = set()
    for _n, params, value in c.all("EXDATE"):
        for part in value.split(","):
            s = _stamp(part, params, tzmap, default_tz)
            if s is not None:
                exdates.add(s)
    rid = c.get("RECURRENCE-ID")
    recurrence_id = _stamp(rid[2], rid[1], tzmap, default_tz) if rid else None
    attendees, owner_declined = _people(c, owner)
    return _Raw(
        uid=_text(c.value("UID")) or f"noid-{id(c)}",
        title=_text(c.value("SUMMARY")) or "(no title)",
        start=start if not is_date else None, tz=tz, is_date=is_date,
        end=end, duration=duration, rule=rule, rdates=rdates, exdates=exdates,
        recurrence_id=recurrence_id,
        cancelled=c.value("STATUS").strip().upper() == "CANCELLED",
        busy=c.value("TRANSP").strip().upper() != "TRANSPARENT",
        attendees=attendees, owner_declined=owner_declined,
        location=_text(c.value("LOCATION")),
    )


def _until(rule: Rule, tz, tzmap: dict) -> Optional[dt.datetime]:
    if not rule.until:
        return None
    v = rule.until.strip()
    n = _naive(v)
    if n is None:
        return None
    if v.endswith("Z"):
        return n.replace(tzinfo=UTC)
    if "T" not in v:  # a date: the whole of that day counts
        n = n + dt.timedelta(days=1) - dt.timedelta(seconds=1)
    return _aware(n, tz)


def _expand(raws: list[_Raw], ws: dt.datetime, we: dt.datetime, calendar: str,
            tzmap: dict) -> list[Event]:
    masters: dict[str, list[_Raw]] = {}
    overrides: dict[str, dict[int, _Raw]] = {}
    for r in raws:
        if r.recurrence_id is not None:
            overrides.setdefault(r.uid, {})[r.recurrence_id] = r
        else:
            masters.setdefault(r.uid, []).append(r)

    out: list[Event] = []

    def emit(r: _Raw, start: dt.datetime, end: dt.datetime) -> None:
        if r.cancelled or r.owner_declined or r.is_date:
            return
        if start < we and end > ws:
            out.append(Event(uid=r.uid, title=r.title, start=start, end=end,
                             attendees=list(r.attendees), location=r.location,
                             calendar=calendar, busy=r.busy))

    def span(r: _Raw) -> Optional[tuple[dt.datetime, dt.timedelta]]:
        if r.is_date or r.start is None:
            return None
        start = _aware(r.start, r.tz)
        if r.end is not None:
            dur = r.end - start
        else:
            dur = r.duration or dt.timedelta(0)
        return start, max(dur, dt.timedelta(0))

    for uid, lst in masters.items():
        for r in lst:
            sp = span(r)
            if sp is None:
                continue
            first, dur = sp
            starts: list[dt.datetime] = []
            if r.rule is None:
                starts.append(first)
            else:
                until = _until(r.rule, r.tz, tzmap)
                skip = _wall(ws - dur - dt.timedelta(days=1), r.tz)
                stop = _wall(we + dt.timedelta(days=1), r.tz)
                for occ in iter_rrule(r.start, r.rule, skip_to=skip, stop_after=stop):
                    a = _aware(occ, r.tz)
                    if until is not None and a > until:
                        break
                    if a >= we:
                        break
                    if a + dur > ws:
                        starts.append(a)
            starts += r.rdates
            ovs = overrides.get(uid, {})
            for a in starts:
                stamp = int(a.timestamp())
                if stamp in r.exdates:
                    continue
                ov = ovs.pop(stamp, None)
                if ov is not None:
                    osp = span(ov)
                    if osp is not None:
                        emit(ov, osp[0], osp[0] + osp[1])
                    continue
                emit(r, a, a + dur)

    # moved occurrences whose original slot was outside the window, and
    # overrides whose series isn't in the feed
    for ovs in overrides.values():
        for ov in ovs.values():
            osp = span(ov)
            if osp is not None:
                emit(ov, osp[0], osp[0] + osp[1])

    out.sort(key=lambda e: e.start)
    return out


@dataclass
class Calendar:
    name: str
    owner: str                  # the calendar owner's email when the feed says (Google), else ""
    events: list


def parse(text: str, *, window_start: dt.datetime, window_end: dt.datetime) -> Calendar:
    roots = _components(_unfold(text))
    cal = next((c for c in roots if c.kind == "VCALENDAR"), None)
    if cal is None:
        raise CalendarError("That isn't an iCal calendar.")
    name = _text(cal.value("X-WR-CALNAME"))
    owner = name if _EMAIL.match(name) else ""
    tzmap = {}
    for c in cal.children:
        if c.kind == "VTIMEZONE":
            tz = _vtimezone(c)
            if tz is not None:
                tzmap[c.value("TZID").strip()] = tz
    default_tz = resolve_tz(_text(cal.value("X-WR-TIMEZONE")), tzmap)
    raws = []
    for c in cal.children:
        if c.kind == "VEVENT":
            r = _raw_event(c, tzmap, default_tz, owner)
            if r is not None:
                raws.append(r)
    return Calendar(name=name, owner=owner,
                    events=_expand(raws, window_start, window_end, name, tzmap))


def load(url: str, *, now: Optional[dt.datetime] = None,
         past: dt.timedelta = dt.timedelta(hours=18),
         ahead: dt.timedelta = dt.timedelta(days=2),
         transport: Optional[httpx.BaseTransport] = None) -> Calendar:
    """Fetch a feed and return its events around `now`."""
    now = now or dt.datetime.now(UTC)
    cal = parse(fetch(url, transport=transport), window_start=now - past, window_end=now + ahead)
    if not cal.name:
        cal.name = host_of(url) or "Calendar"
        for e in cal.events:
            e.calendar = cal.name
    return cal


# ================================================================ choosing ===

def is_meeting_sized(e: Event) -> bool:
    return dt.timedelta(0) < e.end - e.start <= LONG_EVENT


def pick_current(events: list, now: Optional[dt.datetime] = None, *,
                 exclude=()) -> Optional[Event]:
    """The event a recording starting now is most likely for: one under way or
    starting within 10 minutes. Meetings with other people beat solo blocks,
    busy beats free, then whichever starts closest to now (so at 10:58 the
    11:00 meeting wins over the 10:00 one that's about to end)."""
    now = now or dt.datetime.now(UTC)
    live = [e for e in events
            if e.start - EARLY <= now < e.end and is_meeting_sized(e) and e.key not in exclude]
    if not live:
        return None
    return min(live, key=lambda e: (not e.attendees, not e.busy,
                                    abs((e.start - now).total_seconds())))


def events_on(events: list, day: Optional[dt.date] = None) -> list:
    """Meeting-sized events starting on `day` (local), in order."""
    day = day or dt.date.today()
    return sorted((e for e in events if is_meeting_sized(e) and e.start.astimezone().date() == day),
                  key=lambda e: e.start)


def merge(calendars: list) -> list:
    """All calendars' events, with a meeting that's on two of them listed once."""
    seen, out = set(), []
    for cal in calendars:
        for e in cal.events:
            k = (e.uid, int(e.start.timestamp()))
            if k in seen:
                continue
            seen.add(k)
            out.append(e)
    out.sort(key=lambda e: e.start)
    return out
