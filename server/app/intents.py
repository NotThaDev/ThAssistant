"""Commands answered without the model: whole-sentence matches only, anything else goes to the model."""
import re
from dataclasses import dataclass

# Optional wake words in front of a command: "jarvis what time is it".
_PREFIX = r"(?:(?:jarvis|tha) )?"
_NOT_PUNCT = re.compile(r"[^\w\s']")

_PATTERNS = [
    ("time", re.compile(_PREFIX + r"(?:what time is it|what'?s the time|what is the time|che ore sono|che ora [eè])")),
    ("weather", re.compile(
        _PREFIX + r"what(?:'s| is) the weather(?: like)?(?: today)?(?: in (?P<city>[\w' ]+))?"
        r"|" + _PREFIX + r"che tempo fa(?: oggi)?(?: a (?P<city_it>[\w' ]+))?")),
    ("sleep", re.compile(
        _PREFIX + r"(?:ok |okay )?(?:go to sleep|go asleep|go to bed|time to sleep|goodnight|good night"
        r"|vai a dormire|vai a letto|vai a nanna|a nanna|dormi|buonanotte)"
        r"(?: now| please| adesso| ora| per favore)?(?: jarvis| tha)?")),
    ("face", re.compile(
        _PREFIX + r"make an? (?P<face_en>happy|sad|surprised|angry|neutral) face"
        r"|" + _PREFIX + r"fai (?:la|una) faccia (?P<face_it>felice|triste|sorpresa|arrabbiata|normale)")),
]
_FACE_IT = {"felice": "happy", "triste": "sad", "sorpresa": "surprised", "arrabbiata": "angry", "normale": "neutral"}


@dataclass(frozen=True)
class Intent:
    kind: str  # time | weather | sleep | face
    city: str | None = None  # weather only: the city named in the sentence, None for the default one
    emotion: str | None = None  # face only: one of the names show_face accepts


def normalize(text: str) -> str:
    text = _NOT_PUNCT.sub(" ", text.lower().replace("’", "'"))
    return " ".join(text.split())


def match(text: str) -> Intent | None:
    sentence = normalize(text)
    for kind, pattern in _PATTERNS:
        m = pattern.fullmatch(sentence)
        if not m:
            continue
        groups = m.groupdict()
        if kind == "weather":
            city = groups.get("city") or groups.get("city_it")
            return Intent("weather", city=city)
        if kind == "face":
            emotion = groups.get("face_en") or _FACE_IT[groups["face_it"]]
            return Intent("face", emotion=emotion)
        return Intent(kind)
    return None
