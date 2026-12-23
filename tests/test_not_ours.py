"""Sentences that fit an open slot here but are another skill's: a word in alarms.voc, sky.voc says so."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "ovos_skill_schedule/locale"
#: Emkay's languages (emkay-voice/design's languages.json) have every text. Other
#: languages come one file at a time from OVOS Localize, so they may be partial.
LANGS = ["ca-ES", "da-DK", "de-DE", "en-US", "es-ES", "eu-ES", "fr-FR", "gl-ES", "it-IT", "nb-NO", "nl-NL",
         "pt-BR", "pt-PT", "sv-SE"]
#: the intent -> the word lists that rule it out, as its handler's voc_blacklist says
RULED_OUT = {'start_time': ['alarms', 'sky'], 'end_time': ['alarms', 'sky']}
#: what Emkay's routing test found here and shouldn't
OTHERS = {
    "start_time": {
        "da-DK": ['hvornår begynder det at regne igen'],
        "en-US": ['around here at what time does it start to get light'],
        "pt-BR": ['que horas começa a clarear de manhã', 'que horas começa a ficar escuro'],
    },
    "end_time": {
        "it-IT": ['quando finisce il conto alla rovescia'],
        "es-ES": ['cuándo termina la cuenta atrás', 'a qué hora sale el sol mañana'],
        "gl-ES": ['cando remata a conta atrás'],
        "pt-PT": ['quando acaba a contagem decrescente'],
    },
}


def lines(lang, name):
    return [x.strip() for x in (ROOT / lang / name).read_text(encoding="utf-8").splitlines() if x.strip()]


def ruled_out(lang, intent, said):
    """As Padatious reads an intent's blacklist: whole words."""
    return any(re.search(rf"\b{re.escape(w.lower())}\b", said.lower())
               for voc in RULED_OUT[intent] for w in lines(lang, voc + ".voc"))


@pytest.mark.parametrize("intent,lang,said", [(i, l, s) for i, by_lang in OTHERS.items() for l, ss in by_lang.items() for s in ss])
def test_another_skills_sentence_is_left_alone(intent, lang, said):
    assert ruled_out(lang, intent, said)


@pytest.mark.parametrize("lang", LANGS)
def test_our_own_sentences_are_not_ruled_out(lang):
    for intent in RULED_OUT:
        for line in lines(lang, intent + ".intent"):
            assert not ruled_out(lang, intent, line), line
