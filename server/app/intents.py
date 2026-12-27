"""Commands answered without the model. Time and sleep match inside a short sentence (up to 6 extra words each side),
weather anywhere in the sentence; anything else goes to the model. Asking for a dashboard by name or closing it
matches only the whole sentence."""
import re
from dataclasses import dataclass

# Optional wake words in front of a command: "jarvis what time is it".
_PREFIX = r"(?:(?:jarvis|tha) )?"
_NOT_PUNCT = re.compile(r"[^\w\s']")
_MAX_EXTRA_WORDS = 6

_TIME = re.compile(r"\b(?:what time is it|what'?s the time|what is the time|tell me the time|che ore sono|che ora [eè]|dimmi l'(?:ora|orario))\b")
_TIME_PREPS = {"in", "a", "ad", "at", "per", "for", "di", "of", "da"}  # "what time is it in Tokyo" is not ours
_SLEEP = re.compile(
    r"\b(?:go to sleep|go asleep|go to bed|time to sleep|goodnight|good night"
    r"|vai a dormire|vai a letto|vai a nanna|a nanna|dormi|buonanotte)\b")
_SLEEP_OTHER = re.compile(r"\b(?:wake|svegl\w*|at|alle|remind\w*|ricord\w*|timer|domani|tomorrow)\b")  # "wake me at seven" is for the model

_WEATHER = re.compile(
    # "che tempo" with any verb ("porta", "avremo"...), unless it is about how long something takes.
    r"\b(?:che tempo(?! (?:ci (?:vuole|mette|metto|serve)|serve|occorre|impieg\w*|hai|ho|di cottura))"
    r"(?: (?!(?:a|ad|in|per|di|oggi|domani|stasera)\b)[\w']+){0,2}|com(?:e|')?\s*[eè]\s+il\s+tempo|meteo|previsioni"
    r"|piove|pioverà|piovera|nevica|nevicherà|nevichera|(?:ombrell|umbrell)\w*"
    r"|quanti gradi (?:fa|ci sono|c'?[eè]|ce ne sono|sono)|che temperatura (?:fa|c'?[eè]|ce)"
    r"|temperatura (?:fuori|esterna)|weather|forecast|will it rain|is it (?:raining|snowing)"
    r"|how (?:hot|cold) is it|temperature outside)\b")
_PREPS = {"a", "ad", "in", "per", "for", "di"}  # before the city
# Words that are neither a city nor a day: "oggi", "domani", "like" in "what's the weather like in Milan".
_FILLER = re.compile(
    r"\b(?:oggi|domani|today|tomorrow|stasera|stanotte|stamattina|stamani|tonight|this morning|this afternoon|fuori|outside"
    r"|this evening|questa settimana|this week|like|now|adesso|ora|per favore|please|jarvis|tha)\b")
_UNSUPPORTED_DAY = re.compile(
    r"\b(?:dopodomani|day after tomorrow|prossima settimana|settimana prossima|next week|weekend|fine settimana"
    r"|lunedì|lunedi|martedì|martedi|mercoledì|mercoledi|giovedì|giovedi|venerdì|venerdi|sabato|domenica"
    r"|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b")
_TOMORROW = re.compile(r"\b(?:domani|tomorrow)\b")
# Asking for a dashboard by name, or closing it: whole sentence only, so "show me the weather in Milan" stays a weather question.
_DASHBOARD = r"dash ?board"
_SHOW = re.compile(
    _PREFIX + r"(?:"
    r"(?:show(?: me)?|open) (?:the )?(?P<en>weather|clock|time|timer)(?: " + _DASHBOARD + r")?"
    r"|(?:the )?(?P<en2>weather|clock|timer) " + _DASHBOARD +
    r"|(?:mostra(?:mi)?|apri|fammi vedere) (?:il |l')?(?P<it>meteo|orologio|orario|ora|timer)(?: " + _DASHBOARD + r")?"
    r"|(?:(?:mostra(?:mi)?|apri|fammi vedere) )?(?:la )?" + _DASHBOARD + r" (?:del |dell'|di )?(?P<it2>meteo|orologio|timer)"
    r"|(?P<it3>meteo|orologio|timer) " + _DASHBOARD +
    r")(?: please| per favore)?")
_SHOW_KIND = {"weather": "weather", "meteo": "weather", "clock": "time", "time": "time",
              "orologio": "time", "orario": "time", "ora": "time", "timer": "timer"}
# The timer is not here: "chiudi il timer" may mean cancel it, so the model answers.
_CLOSE = re.compile(
    _PREFIX + r"(?:(?:close|hide) (?:the )?(?:weather|clock|" + _DASHBOARD + r"|screen)"
    r"|(?:chiudi|nascondi) (?:il meteo|l'orologio|la " + _DASHBOARD + r"|lo schermo))(?: please| per favore)?")

_PATTERNS = [
    # Saying thanks or bye ends the conversation: whole sentence only, so "thanks, and tomorrow?" goes on.
    ("thanks", re.compile(
        _PREFIX + r"(?:ok |okay |va bene )?(?:(?:thank you|thanks)(?: very much| so much)?|bye(?: bye)?|goodbye|that's all"
        r"|grazie(?: mille| tante)?|a posto(?: così| grazie)?|basta così|ciao ciao|arrivederci|a dopo)(?: jarvis| tha)?")),
    ("face", re.compile(
        _PREFIX + r"make an? (?P<face_en>happy|sad|surprised|angry|neutral) face"
        r"|" + _PREFIX + r"fai (?:la|una) faccia (?P<face_it>felice|triste|sorpresa|arrabbiata|normale)")),
]
_FACE_IT = {"felice": "happy", "triste": "sad", "sorpresa": "surprised", "arrabbiata": "angry", "normale": "neutral"}


@dataclass(frozen=True)
class Intent:
    kind: str  # time | weather | timer (show it) | close | sleep | thanks | face
    city: str | None = None  # weather only: the city named in the sentence, None for the saved one
    day: str | None = None  # weather only: today | tomorrow | unsupported (any other day)
    emotion: str | None = None  # face only: one of the names show_face accepts
    by_name: bool = False  # the dashboard was asked for by name: it stays open until the user closes it


def normalize(text: str) -> str:
    text = _NOT_PUNCT.sub(" ", text.lower().replace("’", "'"))
    return " ".join(text.split())


def _find(pattern: re.Pattern, sentence: str) -> re.Match | None:
    for m in pattern.finditer(sentence):
        before, after = sentence[:m.start()].split(), sentence[m.end():].split()
        if len(before) <= _MAX_EXTRA_WORDS and len(after) <= _MAX_EXTRA_WORDS:
            return m
    return None


def _weather(sentence: str, m: re.Match) -> Intent | None:
    if _UNSUPPORTED_DAY.search(sentence):
        return Intent("weather", day="unsupported")
    day = "tomorrow" if _TOMORROW.search(sentence) else "today"
    rest = _FILLER.sub(" ", sentence[m.end():]).split()
    if not rest:
        return Intent("weather", day=day)
    if rest[0] not in _PREPS:  # "what's the weather like on Mars": not a city we can look up, the model answers
        return None
    return Intent("weather", city=" ".join(rest[1:]) or None, day=day)


def match(text: str) -> Intent | None:
    sentence = normalize(text)
    if _CLOSE.fullmatch(sentence):
        return Intent("close")
    m = _SHOW.fullmatch(sentence)
    if m:
        kind = _SHOW_KIND[next(g for g in m.groups() if g)]
        return Intent(kind, day="today" if kind == "weather" else None, by_name=True)

    m = _find(_TIME, sentence)
    if m and not set(sentence[m.end():].split()) & _TIME_PREPS:
        return Intent("time")

    m = _WEATHER.search(sentence)
    if m:
        return _weather(sentence, m)

    if _find(_SLEEP, sentence) and not _SLEEP_OTHER.search(sentence):
        return Intent("sleep")

    for kind, pattern in _PATTERNS:
        m = pattern.fullmatch(sentence)
        if m:
            if kind == "thanks":
                return Intent("thanks")
            groups = m.groupdict()
            emotion = groups.get("face_en") or _FACE_IT[groups["face_it"]]
            return Intent("face", emotion=emotion)
    return None
