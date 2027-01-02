"""Lengths of time in words, for timers: "un'ora e mezza", "10 minutes and 30 seconds"."""

_UNITS = {name: seconds for seconds, names in (
    (1, "secondo secondi second seconds"), (60, "minuto minuti minute minutes"), (3600, "ora ore hour hours"),
) for name in names.split()}
_NAMES = {
    "en": (("hour", "hours"), ("minute", "minutes"), ("second", "seconds"), " and "),
    "it": (("ora", "ore"), ("minuto", "minuti"), ("secondo", "secondi"), " e "),
}
_FIXED = (  # longest first; the apostrophes are already spaces
    ("tre quarti d ora", "45 minuti"), ("un quarto d ora", "15 minuti"), ("mezz ora", "30 minuti"),
    ("mezza ora", "30 minuti"), ("half an hour", "30 minutes"), ("half hour", "30 minutes"),
)


def _number_words() -> dict[str, int]:
    words = {"un": 1, "una": 1, "a": 1, "an": 1}
    italian = ("uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici quindici sedici "
               "diciassette diciotto diciannove").split()
    english = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
               "seventeen eighteen nineteen").split()
    tens = (("venti", "twenty"), ("trenta", "thirty"), ("quaranta", "forty"), ("cinquanta", "fifty"),
            ("sessanta", "sixty"), ("settanta", "seventy"), ("ottanta", "eighty"), ("novanta", "ninety"))
    for names in (italian, english):
        words |= {name: n for n, name in enumerate(names, 1)}
    for ten, (it, en) in enumerate(tens, 2):
        words |= {it: ten * 10, en: ten * 10}
        for unit in range(1, 10):
            stem = it[:-1] if unit in (1, 8) else it  # ventuno, ventotto
            words[stem + italian[unit - 1]] = words[f"{en} {english[unit - 1]}"] = ten * 10 + unit
        words[it + "tré"] = ten * 10 + 3
        words[it[:-1] + "un"] = ten * 10 + 1  # "ventun minuti"
    return words


_NUMBERS = _number_words()
_ARTICLES = {"un", "una", "a", "an"}
# "centro" is "cento" misheard: "metti il volume al centro".
_PERCENTS = {"zero": 0, "cento": 100, "centro": 100, "hundred": 100, "a hundred": 100, "one hundred": 100}


def percent(text: str) -> int | None:
    """A number from 0 to 100, in digits or words; higher only in digits. None if it is not a number."""
    if text.isascii() and text.isdigit():
        return int(text)
    return None if text in _ARTICLES else _PERCENTS.get(text, _NUMBERS.get(text))


def parse(text: str) -> int | None:
    """Seconds, or None if any word of the text is not part of a length of time."""
    text = text.replace("'", " ")
    for words, minutes in _FIXED:
        text = text.replace(words, minutes)
    words = text.split()
    total, unit, i = 0, None, 0
    while i < len(words):
        if unit and words[i] in ("e", "and"):
            i += 1
        rest = words[i:]
        if unit and rest and (rest[0] in ("mezzo", "mezza") or rest[:2] == ["a", "half"]):
            total += unit // 2
            i += 2 if rest[0] == "a" else 1
            unit = None
            continue
        size = 2 if " ".join(rest[:2]) in _NUMBERS else 1  # "twenty five"
        name = " ".join(rest[:size])
        number = int(name) if name.isascii() and name.isdigit() else _NUMBERS.get(name)
        unit = _UNITS.get(rest[size]) if len(rest) > size else None
        if number is None or unit is None:
            return None
        total += number * unit
        i += size + 1
    return total or None


def say(seconds: int, language: str) -> str:
    """90 -> "1 minute and 30 seconds"."""
    *names, joiner = _NAMES[language]
    counts = (seconds // 3600, seconds % 3600 // 60, seconds % 60)
    return joiner.join(f"{n} {one if n == 1 else many}" for n, (one, many) in zip(counts, names) if n)
