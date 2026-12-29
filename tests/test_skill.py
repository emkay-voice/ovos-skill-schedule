"""Checks that run without OpenVoiceOS running: `pytest`.

The skill asks ovos-PHAL-plugin-calendar; here both are on one fake bus, at a
fixed "now" (Friday 4 December 2026, 19:00 in Copenhagen).
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

ROOT = Path(__file__).parent.parent
PACKAGE = ROOT / "ovos_skill_schedule"
sys.path.insert(0, str(ROOT))
import ovos_skill_schedule as pkg  # noqa: E402
from ovos_skill_schedule import find_person  # noqa: E402

SKILL_ID = "ovos-skill-schedule.emkay-voice"
#: Emkay's languages (emkay-voice/design's languages.json) have every text. Other
#: languages come one file at a time from OVOS Localize, so they may be partial.
LANGS = ["ca-ES", "da-DK", "de-DE", "en-US", "es-ES", "eu-ES", "fr-FR", "gl-ES", "it-IT", "nb-NO", "nl-NL",
         "pt-BR", "pt-PT", "sv-SE"]
CPH = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 12, 4, 19, 0, tzinfo=CPH)


def test_the_person_as_said():
    people = ["Emil", "Mor", "Sonia"]
    assert find_person("emil", people) == "Emil"
    assert find_person("emils", people) == "Emil"
    assert find_person("emil's", people) == "Emil"
    assert find_person("lille sonia", people) == "Sonia"
    assert find_person("karl", people) is None


def test_every_language_has_the_same_files():
    first = sorted(f.name for f in (PACKAGE / "locale" / LANGS[0]).iterdir())
    for lang in LANGS[1:]:
        assert sorted(f.name for f in (PACKAGE / "locale" / lang).iterdir()) == first, lang


def test_golden_utterances_are_for_this_skill():
    for f in (ROOT / "test" / "end2end").glob("golden_utterances_*.jsonl"):
        for line in f.read_text().splitlines():
            if line.strip():
                assert json.loads(line)["skill_id"] == SKILL_ID, f.name


@pytest.fixture
def talk(tmp_path, monkeypatch):
    from ovos_phal_plugin_calendar import CalendarPlugin, times
    times.set_zone(CPH)
    bus = FakeBus()
    cal = CalendarPlugin(bus=bus, config={"data_dir": str(tmp_path), "lang": "en-us", "poll": 3600})

    def ask(t, d):
        return bus.wait_for_response(Message(t, d), t + ".response", 2).data
    week = ask("ovos.calendar.calendar.add", {"title": "Emil", "kind": "schedule", "cycle_weeks": 2,
                                              "person": "Emil", "starts": "2026-11-30"})["calendar"]
    # week A: Monday school 8:00-14:00, Saturday football (all day)
    ask("ovos.calendar.event.add", {"calendar": week["id"], "title": "Math",
                                    "start": "2026-11-30T08:00:00+01:00", "end": "2026-11-30T09:30:00+01:00"})
    ask("ovos.calendar.event.add", {"calendar": week["id"], "title": "Danish",
                                    "start": "2026-11-30T12:00:00+01:00", "end": "2026-11-30T14:00:00+01:00"})
    ask("ovos.calendar.event.add", {"calendar": week["id"], "title": "Football", "start": "2026-12-05"})
    spoken = []
    bus.on("speak", lambda m: spoken.append((Message.deserialize(m) if isinstance(m, str) else m).data))
    skill = pkg.ScheduleSkill(bus=bus, skill_id=SKILL_ID)
    monkeypatch.setattr(skill, "_now", lambda: NOW)

    def say(handler, utterance, person):
        spoken.clear()
        getattr(skill, handler)(Message("intent", {"utterance": utterance, "person": person, "lang": "en-US"}))
        return [s["meta"]["dialog"] for s in spoken], [s["utterance"] for s in spoken]
    yield say
    skill.shutdown()
    cal.shutdown()


def test_a_day_of_the_schedule(talk):
    dialogs, said = talk("handle_day", "what does emil have tomorrow", "emil")
    assert dialogs == ["day_schedule"] and "Football" in said[0]
    assert talk("handle_day", "what does emil have on monday", "emil")[0] == ["nothing"]     # week B
    dialogs, said = talk("handle_day", "what does emil have on december 14", "emils")
    assert dialogs == ["day_schedule"] and "Math" in said[0] and "Danish" in said[0]


def test_when_the_day_starts_and_ends(talk):
    dialogs, said = talk("handle_starts", "when does emil start on december 14", "emil")
    assert dialogs == ["starts_at"] and "Math" in said[0] and "eight" in said[0]
    dialogs, said = talk("handle_done", "when is emil done on december 14", "emil")
    assert dialogs == ["done_at"] and "two" in said[0]


def test_someone_without_a_schedule(talk):
    assert talk("handle_day", "what does karl have tomorrow", "karl")[0] == ["no_schedule"]


# ---- the weekdays --------------------------------------------------------------------------

@pytest.mark.parametrize("lang", LANGS)
def test_every_golden_sentence_is_understood(lang):
    """All of the skill's intents trained together. Only a few weekdays were in the sentences once, and the rest
    weren't understood."""
    padatious = pytest.importorskip("ovos_padatious")
    box = padatious.IntentContainer(None)
    for f in (PACKAGE / "locale" / lang).glob("*.intent"):
        words = f.with_suffix(".blacklist")
        box.add_intent(f.name, f.read_text().splitlines(),
                       blacklisted_words=words.read_text().splitlines() if words.exists() else [])
    box.train()
    for line in (ROOT / "test" / "end2end" / f"golden_utterances_{lang}.jsonl").read_text().splitlines():
        want = json.loads(line)
        got = box.calc_intent(want["utterance"])
        assert (got.name, got.conf > 0.9) == (want["intent_label"], True), (want["utterance"], got)
