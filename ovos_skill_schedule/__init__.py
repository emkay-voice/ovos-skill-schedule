"""Schedules by voice: the school week, work shifts, training - a cycle of weeks.

"What does Emil have tomorrow?", "when does Emil start on Monday?", "when is
Mum done on Saturday?". A schedule is a calendar of kind ``schedule`` in
ovos-PHAL-plugin-calendar, for a person (filled in on its control panel
page); this skill only asks and speaks.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Optional

import ovos_date_parser as dp
from ovos_bus_client.message import Message
from ovos_workshop.decorators import intent_handler
from ovos_workshop.skills import OVOSSkill

TIMEOUT = 5


def _norm(text: str) -> str:
    return " ".join((text or "").casefold().split())


def find_person(said: str, people: list[str]) -> Optional[str]:
    """The person said, as the schedules call them: "emils" and "emil's" find "Emil"."""
    s = _norm(said).strip(" ?.!")
    for p in people:
        if _norm(p) == s:
            return p
    for p in sorted(people, key=len, reverse=True):
        n = _norm(p)
        if n and s.startswith(n) and len(s) - len(n) <= 2:      # emils, emil's
            return p
        if n and n in s.split():
            return p
    return None


def day_of(text: str, lang: str, now: datetime) -> date:
    """The day said ("tomorrow", "on Friday"); today when none is."""
    try:
        found = dp.extract_datetime(text or "", anchorDate=now, lang=lang)
    except Exception:
        found = None
    return found[0].date() if found else now.date()


class ScheduleSkill(OVOSSkill):

    def _ask(self, message: Message, msg_type: str, data: dict) -> Optional[dict]:
        reply = self.bus.wait_for_response(message.forward(msg_type, data), msg_type + ".response", TIMEOUT)
        if reply is None:
            self.speak_dialog("no_calendar_here")
            return None
        if reply.data.get("ok") is False:
            self.speak_dialog("calendar_trouble")
            return None
        return reply.data

    def _now(self) -> datetime:
        return dp.now_local()

    def _lang(self, message: Message) -> str:
        return message.data.get("lang") or self.lang

    def _render(self, name: str, data: Optional[dict] = None) -> str:
        return self.resources.render_dialog(name, data or {})

    def _day(self, d: date, message: Message) -> str:
        today = self._now().date()
        if d == today:
            return self._render("today")
        if d == today + timedelta(days=1):
            return self._render("tomorrow")
        return dp.nice_weekday(datetime.combine(d, time(0)), lang=self._lang(message))

    def _time(self, iso: str, message: Message) -> str:
        fmt = (self.config_core or {}).get("time_format", "half")
        when = datetime.fromisoformat(iso).astimezone(self._now().tzinfo)
        return dp.nice_time(when, lang=self._lang(message), use_24hour=fmt == "full", use_ampm=False)

    def _and(self) -> str:
        return (self.voc_list("and") or ["and"])[0]

    def _join(self, parts: list[str]) -> str:
        if len(parts) < 2:
            return "".join(parts)
        return ", ".join(parts[:-1]) + f" {self._and()} " + parts[-1]

    def _schedule_day(self, message: Message) -> Optional[tuple[str, date, list]]:
        """(the person, the day, their timed events that day) - or None, said why."""
        said = message.data.get("person") or ""
        cals = self._ask(message, "ovos.calendar.calendars.get", {})
        if cals is None:
            return None
        schedules = [c for c in cals.get("calendars", []) if c.get("kind") == "schedule" and c.get("person")]
        person = find_person(said, sorted({c["person"] for c in schedules}))
        if person is None:
            self.speak_dialog("no_schedule", {"person": said})
            return None
        now = self._now()
        d = day_of(message.data.get("utterance", ""), self._lang(message), now)
        start = datetime.combine(d, time(0), tzinfo=now.tzinfo)
        got = self._ask(message, "ovos.calendar.events.get",
                        {"start": start.isoformat(), "end": (start + timedelta(days=1)).isoformat(),
                         "calendars": [c["id"] for c in schedules if c["person"] == person]})
        if got is None:
            return None
        return person, d, got.get("events", [])

    @intent_handler("schedule_day.intent")
    def handle_day(self, message: Message):
        found = self._schedule_day(message)
        if found is None:
            return
        person, d, events = found
        if not events:
            return self.speak_dialog("nothing", {"person": person, "day": self._day(d, message)})
        parts = [self._render("event_all_day", {"title": e["title"]}) if e.get("all_day") else
                 self._render("event_at", {"title": e["title"], "time": self._time(e["start"], message)})
                 for e in events]
        self.speak_dialog("day_schedule", {"person": person, "day": self._day(d, message),
                                           "events": self._join(parts)})

    # {person} also fits a countdown and the rain: those words make it another skill's
    @intent_handler("start_time.intent", voc_blacklist=["alarms", "sky"])
    def handle_starts(self, message: Message):
        found = self._schedule_day(message)
        if found is None:
            return
        person, d, events = found
        timed = [e for e in events if not e.get("all_day")]
        if not timed:
            return self.speak_dialog("nothing", {"person": person, "day": self._day(d, message)})
        self.speak_dialog("starts_at", {"person": person, "day": self._day(d, message),
                                     "time": self._time(timed[0]["start"], message), "title": timed[0]["title"]})

    @intent_handler("end_time.intent", voc_blacklist=["alarms", "sky"])
    def handle_done(self, message: Message):
        found = self._schedule_day(message)
        if found is None:
            return
        person, d, events = found
        timed = [e for e in events if not e.get("all_day")]
        if not timed:
            return self.speak_dialog("nothing", {"person": person, "day": self._day(d, message)})
        last = max(timed, key=lambda e: e.get("end") or e["start"])
        self.speak_dialog("done_at", {"person": person, "day": self._day(d, message),
                                   "time": self._time(last.get("end") or last["start"], message)})
