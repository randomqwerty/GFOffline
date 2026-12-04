"""Daily sign-in (Index/attendance), as the live server does it (packet log of 2026-12-01).

Reply (HomeEventController$$RequestAttendanceInfoHandle):
  {"attendance_type1": [this month's calendar: {"day", "start_time", "end_time", "attendance_type", "prize_id"}
                        and the row's reward fields],
   "attendant1": {"attendance_type1_day", "attendance_type1_time"} when today's sign-in was granted, else []}
attendance_type1_day is the next day to sign in for (2 after signing in on day 1); attendance_type1_time is when
the next sign-in is due (the start of the next server day): the client copies both to UserRecord, and
Data$$NeedsAttendance opens the sign-in window at login while that time has passed. The client asks again on every
home visit while its calendar list is empty (HomeEventController$$CheckAttendanceInfoList), so the calendar is
always sent; the reward is granted once per server day. It comes as a "Login reward" mail (type 5), which the
client claims on its next Index/home (Index/getResourceInMail) and shows as "Sign in successful!".
The new-player sign-in is the same with attendance_type2 / attendant2 / attendance_type2_day and _time: a 7-day
calendar whose catchdata rows run in dated windows (2026-11-24 to 12-07, 12-24 to 01-06, ...), one mail per day
until its last day. APPROXIMATION: live sent it to an account made inside the window; here an account gets it when
it was made (user_info reg_time) inside the window or in the 14 days before it opened. Otherwise both are [].
Saves written before 2026-10-30 kept the start of the sign-in day as the due time, and before 2026-12-01 the last
day signed instead of the next; both are moved on once (user_record._attendance_next, _attendance_day_next).
"""
import datetime
import logging
import time

from . import stc

log = logging.getLogger("gfserver.attendance")

# Same day boundary as handlers._server_clock: the EN server rolls over at 00:00 UTC-8.
SERVER_DAY_TZ = datetime.timezone(datetime.timedelta(hours=-8))


def _calendar(local, kind="1"):
    stamp = local.strftime("%Y-%m-%d %H:%M:%S")
    rows = [r for r in stc.catch("attendance_info")
            if r["attendance_type"] == kind and r["start_time"] <= stamp <= r["end_time"]]
    return sorted(rows, key=lambda r: int(r["day"]))


def _reward(r):
    """A day's reward: its prize package when it names one, else the row's own fields."""
    from . import quests
    if int(r.get("prize_id") or 0):
        return quests._reward(quests.prizes().get(int(r["prize_id"]), {}))
    return quests._reward(r)


def _client_row(r):
    """A calendar day. With prize_id 0 the client reads the reward from the row itself
    (AttendanceInfo$$.ctor: Package$$.ctor on the row; else the prize table by prize_id), so the
    row carries its fields (player report: the monthly sign-in showed no rewards without them)."""
    out = {"day": int(r["day"]), "start_time": r["start_time"], "end_time": r["end_time"],
           "attendance_type": int(r["attendance_type"]), "prize_id": int(r["prize_id"] or 0)}
    if not out["prize_id"]:
        out.update(_reward(r))
    return out


def _migrate(rec):
    """Older saves stored the start of the sign-in day; the client wants the next due time."""
    if not rec.get("_attendance_next"):
        if int(rec.get("attendance_type1_time") or 0):
            rec["attendance_type1_time"] = int(rec["attendance_type1_time"]) + 86400
        rec["_attendance_next"] = 1
    if not rec.get("_attendance_day_next"):
        if int(rec.get("attendance_type1_day") or 0):
            rec["attendance_type1_day"] = int(rec["attendance_type1_day"]) + 1
        rec["_attendance_day_next"] = 1


NEW_PLAYER_LEAD = 14 * 86400   # an account made this long before a new-player window opened still gets it


def _new_player(state, calendar):
    """The new-player calendar's window start as a timestamp, when this account gets it."""
    if not calendar:
        return None
    start = int(datetime.datetime.strptime(calendar[0]["start_time"], "%Y-%m-%d %H:%M:%S")
                .replace(tzinfo=SERVER_DAY_TZ).timestamp())
    reg = int(state.get("user_info", {}).get("reg_time") or 0)
    return start if reg >= start - NEW_PLAYER_LEAD else None


def _sign(state, rec, kind, calendar, day, now, today):
    """Grant day `day` of a calendar: the next day and due time go in user_record, the reward in a mail."""
    row = next((r for r in calendar if int(r["day"]) == day), None)
    rec[f"attendance_type{kind}_day"], rec[f"attendance_type{kind}_time"] = day + 1, today + 86400
    if row is not None:
        from . import quests
        mail = quests.send_mail(state, 5, 0, "Login reward", _reward(row), now)
        mail["content"] = "Login reward:"
    return {f"attendance_type{kind}_day": day + 1, f"attendance_type{kind}_time": today + 86400}


def attendance(state, body, now=None):
    now = now or int(time.time())
    local = datetime.datetime.fromtimestamp(now, SERVER_DAY_TZ)
    today = int(local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    rec = state.setdefault("user_record", {})
    _migrate(rec)
    calendar = _calendar(local)
    due = int(rec.get("attendance_type1_time") or 0)
    day = int(rec.get("attendance_type1_day") or 0)
    got = []
    if due <= now and calendar:
        last_local = datetime.datetime.fromtimestamp(max(0, due - 86400), SERVER_DAY_TZ)
        if (last_local.year, last_local.month) != (local.year, local.month):
            day = 1
        got = _sign(state, rec, 1, calendar, max(1, day), now, today)
    reply = {"attendance_type1": [_client_row(r) for r in calendar], "attendant1": got,
             "attendance_type2": [], "attendant2": []}
    calendar2 = _calendar(local, "2")
    window = _new_player(state, calendar2)
    if window is not None:
        if int(rec.get("_attendance2_window") or 0) != window:
            rec["_attendance2_window"], rec["attendance_type2_day"], rec["attendance_type2_time"] = window, 1, 0
        day2 = max(1, int(rec.get("attendance_type2_day") or 0))
        if int(rec.get("attendance_type2_time") or 0) <= now and day2 <= max(int(r["day"]) for r in calendar2):
            reply["attendant2"] = _sign(state, rec, 2, calendar2, day2, now, today)
        reply["attendance_type2"] = [_client_row(r) for r in calendar2]
    return reply
