"""Commands answered without the model. Time and sleep match inside a short sentence (up to 6 extra words each side),
weather anywhere in the sentence; anything else goes to the model. Asking for a dashboard by name or closing it
matches only the whole sentence."""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app import durations

# Optional wake words in front of a command: "jarvis what time is it".
_PREFIX = r"(?:(?:thavis|davis|jarvis|tha) )?"
# The speech model often gets the last vowel wrong: "mostre il timer".
_SHOW_IT = r"(?:mostr[aeio](?:mi)?|apri|fammi vedere)"
# One word before a stop is often the wake word misheard: "Degis. Luminosità all'80%", "Dei, mostrami lo stato".
_FIRST_WORD = re.compile(r"\s*[^\W\d]+[.,!?]\s+(?=\S)")
_NOT_PUNCT = re.compile(r"[^\w\s']")
_MAX_EXTRA_WORDS = 6

_TIME = re.compile(r"\b(?:what time is it|what'?s the time|what is the time|tell me the time|che ore sono|che ora [eè]|dimmi l'(?:ora|orario))\b")
_TIME_PREPS = {"in", "a", "ad", "at", "per", "for", "di", "of", "da"}  # "what time is it in Tokyo" is not ours
_TIME_WHOLE = re.compile(_PREFIX + r"dimmilo ora(?: per favore)?")  # only as the whole sentence: "dimmilo ora che hai finito" is not ours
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
MAX_DAY = 14  # Open-Meteo lists 16 days, but the last one can come without values
UNSUPPORTED_DAY = -1
_NO_SINGLE_DAY = re.compile(
    r"\b(?:prossima settimana|settimana prossima|next week|weekend|week end|fine settimana)\b")
_AFTER_TOMORROW = re.compile(r"\b(?:dopodomani|dopo domani|(?:the )?day after tomorrow)\b")
_TOMORROW = re.compile(r"\b(?:domani|tomorrow)\b")
_WEEKDAYS = {name: number for number, names in enumerate((
    "lunedì lunedi monday", "martedì martedi tuesday", "mercoledì mercoledi wednesday", "giovedì giovedi thursday",
    "venerdì venerdi friday", "sabato saturday", "domenica sunday")) for name in names.split()}
_MONTHS = {name: number for number, names in enumerate((
    "gennaio january", "febbraio february", "marzo march", "aprile april", "maggio may", "giugno june", "luglio july",
    "agosto august", "settembre september", "ottobre october", "novembre november", "dicembre december"), 1)
    for name in names.split()}
_WD, _MO = "|".join(_WEEKDAYS), "|".join(_MONTHS)
# A bare number is not a date: it needs an article, a weekday, a month or "th" ("il 30", "sabato 2", "3 gennaio", "30th").
_DATES = [re.compile(p) for p in (
    rf"\b(?:(?:{_WD}) )?(?:on )?(?P<m>{_MO}) (?:the )?(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b",
    rf"\b(?:(?:{_WD}) )?(?:on )?(?:the )?(?P<d>\d{{1,2}})(?:st|nd|rd|th)(?: (?:of )?(?P<m>{_MO}))?\b",
    rf"\b(?:(?:{_WD}) )?(?:(?:il|del|al) |l'|dell'|all')?(?P<d>\d{{1,2}}|primo) (?:of )?(?P<m>{_MO})\b",
    rf"\b(?:(?:(?:{_WD}) )?(?:(?:il|del|al) |l'|dell'|all')|(?:{_WD}) )(?P<d>\d{{1,2}}|primo)\b",
)]
_WEEKDAY = re.compile(rf"\b(?:(?:on|next|this|prossimo|prossima|questo|questa) )*(?P<w>{_WD})(?: prossim[oa])?\b")
# Asking for a dashboard by name, or closing it: whole sentence only, so "show me the weather in Milan" stays a weather question.
_DASHBOARD = r"dash ?board"
_SHOW = re.compile(
    _PREFIX + r"(?:"
    r"(?:show(?: me)?|open) (?:the )?(?P<en>weather|clock|time|timer)(?: " + _DASHBOARD + r")?"
    r"|(?:the )?(?P<en2>weather|clock|timer) " + _DASHBOARD +
    r"|" + _SHOW_IT + r" (?:il |l')?(?P<it>meteo|orologio|orario|ora|timer)(?: " + _DASHBOARD + r")?"
    r"|(?:(?:" + _SHOW_IT + r") )?(?:la )?" + _DASHBOARD + r" (?:del |dell'|di )?(?P<it2>meteo|orologio|timer)"
    r"|(?P<it3>meteo|orologio|timer) " + _DASHBOARD +
    r")(?: please| per favore)?")
_SHOW_KIND = {"weather": "weather", "meteo": "weather", "clock": "time", "time": "time",
              "orologio": "time", "orario": "time", "ora": "time", "timer": "timer"}
# The timer is not here: "chiudi il timer" may mean cancel it or hide it, so the model answers.
_CLOSE = re.compile(
    _PREFIX + r"(?:(?:close|hide) (?:the )?(?:weather|clock|usage|" + _DASHBOARD + r"|screen)"
    r"|(?:chiudi|nascondi) (?:il meteo|l'orologio|i consumi|i costi|i token|la " + _DASHBOARD + r"|lo schermo))(?: please| per favore)?")
# AI usage: asked by name (stays open), or as a question (answered with the numbers, the board shows them for a while).
# The sentence must name the AI, tokens, requests or money: "consumi" alone is the electricity of the board.
_AI = r"(?:ai|ia|intelligenza artificiale)"
_OF_AI = r"(?:(?:dell' ?|della |di |dei )?(?:" + _AI + r"|token))"
_AI_TOPIC = (r"(?:(?:i |il |l')?(?:consum[io]|uso|utilizzo) " + _OF_AI +
             r"|(?:i |il |le )?(?:cost[io]|spese|token)(?: " + _OF_AI + r")?)")
_WHEN = r"(?:oggi|questo mese)"
_USAGE_SHOW = re.compile(
    _PREFIX + r"(?:show (?:me )?(?:the )?(?:(?:ai |token )?usage|(?:ai )?costs?|tokens)|(?:ai )?usage " + _DASHBOARD +
    r"|" + _SHOW_IT + r" (?:la " + _DASHBOARD + r" (?:dei |del |delle |dell' ?|di )?)?" + _AI_TOPIC +
    r"|(?:(?:" + _SHOW_IT + r") )?(?:la )?" + _DASHBOARD + r" (?:(?:dei |del |delle |dell')?" + _AI_TOPIC + r"|" + _OF_AI + r")"
    r"|" + _AI_TOPIC + " " + _DASHBOARD + r")(?: please| per favore)?")
_USAGE_ASK = re.compile(
    _PREFIX + r"(?:"
    r"(?:" + _WHEN + r" )?(?:"
    r"quan[td]o ho speso(?: (?:di|per l'|con l') ?" + _AI + r")?"  # Whisper often writes "quando ho speso"
    r"|quanti token (?:(?:ho|hai|abbiamo) (?:usato|consumato|speso)|consumi|stai (?:usando|consumando))"
    r"|quante richieste (?:ho|hai|abbiamo) (?:usato|fatto)"
    r"|quanto (?:mi )?(?:costi|sei costato|(?:costa|sta costando|è costata|consuma|sta consumando) l' ?" + _AI + r")"
    r"|quanto ho (?:usato|consumato) (?:l'|di ) ?" + _AI + r"|quanta " + _AI + r" ho (?:usato|consumato)"
    r")(?: " + _WHEN + r")?"
    r"|(?:how much have i spent(?: on (?:the )?ai)?|how much (?:do you|does the ai) cost(?: me)?|how much ai have i used"
    r"|how many (?:tokens|requests) have (?:i|you|we) used)(?: (?:today|this month))?"
    r")(?: please| per favore)?")

# Board status, volume and brightness: whole sentence only. The clean-up of the sentence has already removed "%".
# Energy, watts, battery and "consumi" alone are about the board; AI, tokens and money are the AI usage above.
_BOARD = r"(?:la |il |the )?(?:board|scheda|dispositivo)"
_ENERGY = r"(?:energia|corrente|elettricità|batteria)"
_POWER = r"(?:power|energy|electricity|battery)"
_CONSUMES = r"(?:consumi|consuma|usi|usa|(?:stai|sta) (?:consumando|usando))"
_STATUS_BY_NAME = re.compile(
    _PREFIX + r"(?:(?:show(?: me)?|open) (?:the )?(?:board status|" + _POWER + r" (?:usage|consumption|status))(?: " + _DASHBOARD + r")?"
    r"|(?:the )?board status " + _DASHBOARD +
    r"|" + _SHOW_IT + r" (?:lo stato della (?:board|scheda|batteria)|la batteria|(?:la )?" + _DASHBOARD + r" dello stato"
    r"|(?:(?:la )?" + _DASHBOARD + r" dei |i |il )?consum[io](?: (?:energetic[io]|elettric[io]|di " + _ENERGY + r"))?(?: della (?:board|scheda))?)"
    r"|(?:la )?" + _DASHBOARD + r" (?:dello stato|dei consumi)|consumi " + _DASHBOARD + r")(?: please| per favore)?")
_STATUS_QUESTION = re.compile(
    _PREFIX + r"(?:how much battery is left|how is the board doing|quanta batteria hai|come sta la (?:board|scheda)"
    r"|(?:quanto|quanta " + _ENERGY + r"|quanti watt) " + _CONSUMES + r"(?: " + _BOARD + r")?"
    r"|" + _BOARD + r" (?:quanto|quanta " + _ENERGY + r"|quanti watt) " + _CONSUMES +
    r"|(?:qual è|quant'è) il consumo(?: di " + _ENERGY + r")? della (?:board|scheda)"
    r"|how (?:much(?: " + _POWER + r")?|many watts) (?:is " + _BOARD + r" (?:using|consuming)|are you (?:using|consuming)"
    r"|does " + _BOARD + r" (?:use|consume)|do you (?:use|consume))"
    r")(?: (?:adesso|ora|in questo momento|now|right now))?(?: please| per favore)?")
_STATUS_CLOSE = re.compile(
    _PREFIX + r"(?:(?:close|hide) (?:the )?board status|(?:chiudi|nascondi) lo stato)(?: please| per favore)?")
_PERCENT = r"(?: ?per ?c\w+)?"  # also misheard: "percianto"
_NUMBER = r"\d{1,3}|[^\W\d]+(?: [^\W\d]+)??"  # durations.percent says if the words are a number
_LEVEL_EN, _LEVEL_IT = r"(?P<name>volume|brightness)", r"(?P<name>volume|luminosità)"
_SET_LEVEL = [re.compile(_PREFIX + body + r"(?: please| per favore)?") for body in (
    r"(?:(?:set|put|turn) )?(?:the )?" + _LEVEL_EN + r" (?:at |to )?(?:the )?(?P<to>" + _NUMBER + r")" + _PERCENT,
    r"(?:(?:set|put|turn) )?(?:the )?(?P<to>maximum|minimum) " + _LEVEL_EN,
    r"(?:(?:metti|imposta|imposto) )?(?:la |il )?" + _LEVEL_IT + r" (?:al |all'|a )?(?P<to>" + _NUMBER + r")" + _PERCENT,
)]
_STEP_LEVEL = [re.compile(_PREFIX + body + r"(?: please| per favore)?") for body in (
    r"(?:the )?" + _LEVEL_EN + r" (?P<way>up|down)",
    r"turn (?P<way>up|down) (?:the )?" + _LEVEL_EN,
    r"turn (?:the )?" + _LEVEL_EN + r" (?P<way>up|down)",
    r"(?P<way>raise|increase|lower|decrease) (?:the )?" + _LEVEL_EN,
    r"(?P<way>alz[ao]|aument[ao]|abbass[ao]|diminuisc[io]) (?:il |la )?" + _LEVEL_IT,  # "aumento": misheard
)]
_UP = {"up", "raise", "increase", "alza", "alzo", "aumenta", "aumento"}
LEVEL_STEP = 10
MIN_LEVEL = 10  # a black screen looks broken, and with no volume the answer is not heard: that takes an explicit "volume 0"
_LIMITS = {"max": 100, "maximum": 100, "massimo": 100, "massima": 100,
           "min": MIN_LEVEL, "minimum": MIN_LEVEL, "minimo": MIN_LEVEL, "minima": MIN_LEVEL}

_TIMER = r"(?:timer|countdown|conto alla rovescia)"
_ASK = _PREFIX + r"(?:(?:puoi|mi|can you|could you|please|per favore) )*"
_POLITE = r"(?: please| per favore| grazie| thanks)?"
# The length is checked by durations.parse: if it has any other word, the model answers.
_SET_VERB = (r"(?:(?:metti(?:mi)?|mettere|imposta(?:mi|re)?|imposto|avvia(?:re)?|attiva(?:re)?|crea(?:re)?|fammi|fai partire"
             r"|set|start|make|create|give me) )?")
_SET_TIMER = [re.compile(_ASK + _SET_VERB + body + _POLITE) for body in (
    r"(?:un |il |a |the )?" + _TIMER + r" (?:di |da |per |for |of )?(?P<length>.+?)",
    r"(?:a |an )?(?P<length>.+?) (?:di )?" + _TIMER,
)]
_CANCEL_TIMER = re.compile(
    _ASK + r"(?:ferma(?:re)?|annulla(?:re)?|cancella(?:re)?|stoppa(?:re)?|interrompi|elimina|togli|disattiva|spegni"
    r"|stop|cancel|end|delete|remove|clear|turn off) (?:il |the |my )?" + _TIMER + _POLITE)
MAX_TIMER = 86400  # as on the board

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
    kind: str  # time | weather | timer | usage | status (show it) | set_timer | cancel_timer | close | sleep | thanks | face | volume | brightness
    city: str | None = None  # weather only: the city named in the sentence, None for the saved one
    day: int | None = None  # weather only: days from today, UNSUPPORTED_DAY if it is not in the forecast
    emotion: str | None = None  # face only: one of the names show_face accepts
    seconds: int | None = None  # set_timer only
    level: int | None = None  # volume and brightness: percent
    step: int | None = None  # volume and brightness: points up or down, instead of level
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


def _date_offset(day: int, month: int | None, today: date) -> int:
    """Days from today to the next such date, UNSUPPORTED_DAY if there is none in the forecast."""
    for offset in range(MAX_DAY + 1):
        d = today + timedelta(days=offset)
        if d.day == day and month in (None, d.month):
            return offset
    return UNSUPPORTED_DAY


def _day(sentence: str, today: date) -> tuple[int, str]:
    """Days from today, and the sentence with the day said as "domani", which the other patterns know."""
    if _NO_SINGLE_DAY.search(sentence):
        return UNSUPPORTED_DAY, sentence
    for pattern in _DATES:
        if m := pattern.search(sentence):
            number = 1 if m["d"] == "primo" else int(m["d"])
            offset = _date_offset(number, _MONTHS.get(m.groupdict().get("m")), today)
            break
    else:
        if m := _WEEKDAY.search(sentence):
            offset = (_WEEKDAYS[m["w"]] - today.weekday()) % 7 or 7  # today's own name means next week
        elif m := _AFTER_TOMORROW.search(sentence):
            offset = 2
        else:
            return (1 if _TOMORROW.search(sentence) else 0), sentence
    return offset, f"{sentence[:m.start()]}domani{sentence[m.end():]}"


def _weather(sentence: str, today: date) -> Intent | None:
    day, sentence = _day(sentence, today)
    if day == UNSUPPORTED_DAY:
        return Intent("weather", day=day)
    m = _WEATHER.search(sentence)
    rest = _FILLER.sub(" ", sentence[m.end():]).split()
    while len(rest) > 1 and rest[-1] in _PREPS:  # "a Milano per domani"
        rest.pop()
    if not rest:
        return Intent("weather", day=day)
    if rest[0] not in _PREPS:  # "what's the weather like on Mars": not a city we can look up, the model answers
        return None
    return Intent("weather", city=" ".join(rest[1:]) or None, day=day)


_COMPUTER_WORDS = {"computer", "computers", "pc", "mac", "macbook", "imac", "laptop", "portatile"}
_YES = {"sì", "si", "sì grazie", "sì certo", "certo", "conferma", "confermo", "sì confermo", "procedi", "vai", "ok",
        "va bene", "yes", "yeah", "yep", "yes please", "sure", "confirm", "go ahead", "do it"}
_NO = {"no", "no grazie", "annulla", "lascia stare", "lascia perdere", "non farlo", "fermo", "stop", "cancel",
       "never mind", "don't", "do not"}


def answer(text: str) -> bool | None:
    """A whole sentence that answers a question: True for yes, False for no, None for anything else."""
    sentence = normalize(text)
    if sentence in _YES:
        return True
    if sentence in _NO:
        return False
    return None


def _names_computer(sentence: str, computers) -> bool:
    padded = f" {sentence} "  # whole words only
    if _COMPUTER_WORDS & set(sentence.split()):
        return True
    return any(name and f" {name} " in padded for name in (normalize(c) for c in computers))


def match(text: str, today: date | None = None, computers=()) -> Intent | None:
    if computers and _names_computer(normalize(text), computers):
        return None  # "good night, shut down the studio": the model answers
    if intent := _match(normalize(text), today):
        return intent
    first = _FIRST_WORD.match(text)
    return _match(normalize(text[first.end():]), today) if first else None


def _match(sentence: str, today: date | None) -> Intent | None:
    if _STATUS_CLOSE.fullmatch(sentence):
        return Intent("close")
    if _STATUS_BY_NAME.fullmatch(sentence):
        return Intent("status", by_name=True)
    if _STATUS_QUESTION.fullmatch(sentence):
        return Intent("status")
    for m in filter(None, (p.fullmatch(sentence) for p in _SET_LEVEL)):
        kind = "volume" if m["name"] == "volume" else "brightness"
        level = _LIMITS.get(m["to"], durations.percent(m["to"]))
        if level is not None and level <= 100:
            return Intent(kind, level=level if kind == "volume" else max(level, MIN_LEVEL))
    if m := next(filter(None, (p.fullmatch(sentence) for p in _STEP_LEVEL)), None):
        return Intent("volume" if m["name"] == "volume" else "brightness", step=LEVEL_STEP if m["way"] in _UP else -LEVEL_STEP)
    if _CLOSE.fullmatch(sentence):
        return Intent("close")
    if _USAGE_SHOW.fullmatch(sentence):
        return Intent("usage", by_name=True)
    if _USAGE_ASK.fullmatch(sentence):
        return Intent("usage")
    m = _SHOW.fullmatch(sentence)
    if m:
        kind = _SHOW_KIND[next(g for g in m.groups() if g)]
        return Intent(kind, day=0 if kind == "weather" else None, by_name=True)

    if _CANCEL_TIMER.fullmatch(sentence):
        return Intent("cancel_timer")
    for pattern in _SET_TIMER:
        m = pattern.fullmatch(sentence)
        seconds = durations.parse(m["length"]) if m else None
        if seconds and seconds <= MAX_TIMER:
            return Intent("set_timer", seconds=seconds)

    m = _find(_TIME, sentence)
    if (m and not set(sentence[m.end():].split()) & _TIME_PREPS) or _TIME_WHOLE.fullmatch(sentence):
        return Intent("time")

    if _WEATHER.search(sentence):
        return _weather(sentence, today or datetime.now(ZoneInfo("Europe/Rome")).date())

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
