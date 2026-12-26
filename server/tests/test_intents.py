import pytest

from app import intents


@pytest.mark.parametrize("text, kind, extra", [
    ("What time is it?", "time", {}),
    ("jarvis, what's the time", "time", {}),
    ("Tha what is the time.", "time", {}),
    ("Che ore sono?", "time", {}),
    ("che ora è", "time", {}),
    ("What's the weather like today?", "weather", {"city": None}),
    ("what is the weather in Milan?", "weather", {"city": "milan"}),
    ("What's the weather like today in Milan", "weather", {"city": "milan"}),
    ("Che tempo fa oggi?", "weather", {"city": None}),
    ("tha che tempo fa a Napoli", "weather", {"city": "napoli"}),
    ("Go to sleep.", "sleep", {}),
    ("goodnight", "sleep", {}),
    ("Go asleep!", "sleep", {}),
    ("Vai a dormire", "sleep", {}),
    ("Buonanotte!", "sleep", {}),
    ("Vai a letto!", "sleep", {}),
    ("Ok, vai a nanna adesso", "sleep", {}),
    ("Jarvis, go to bed please", "sleep", {}),
    ("Dormi, Jarvis", "sleep", {}),
    ("make a happy face", "face", {"emotion": "happy"}),
    ("Make an angry face.", "face", {"emotion": "angry"}),
    ("jarvis make a sad face", "face", {"emotion": "sad"}),
    ("make a surprised face", "face", {"emotion": "surprised"}),
    ("make a neutral face", "face", {"emotion": "neutral"}),
    ("fai la faccia felice", "face", {"emotion": "happy"}),
    ("Fai una faccia triste!", "face", {"emotion": "sad"}),
    ("fai la faccia sorpresa", "face", {"emotion": "surprised"}),
    ("fai una faccia arrabbiata", "face", {"emotion": "angry"}),
    ("fai la faccia normale", "face", {"emotion": "neutral"}),
    ("senti, che ore sono?", "time", {}),
    ("e adesso vai a dormire", "sleep", {}),
    ("ok jarvis, go to sleep now please", "sleep", {}),
    ("Che tempo fa domani?", "weather", {"city": None}),
    ("che tempo farà a Roma", "weather", {"city": "roma"}),
    ("com'è il tempo a Napoli", "weather", {"city": "napoli"}),
    ("c'è il meteo a Torino?", "weather", {"city": "torino"}),
    ("previsioni per Milano domani", "weather", {"city": "milano"}),
    ("piove a Firenze?", "weather", {"city": "firenze"}),
    ("pioverà domani", "weather", {"city": None}),
    ("nevica oggi a Bologna", "weather", {"city": "bologna"}),
    ("serve l'ombrello oggi?", "weather", {"city": None}),
    ("quanti gradi fa a Palermo oggi", "weather", {"city": "palermo"}),
    ("che temperatura c'è fuori", "weather", {"city": None}),
    ("weather in London", "weather", {"city": "london"}),
    ("Will it rain tomorrow in Paris?", "weather", {"city": "paris"}),
    ("is it raining in Berlin", "weather", {"city": "berlin"}),
    ("is it snowing", "weather", {"city": None}),
    ("do I need an umbrella", "weather", {"city": None}),
    ("how hot is it in Rome today", "weather", {"city": "rome"}),
    ("how cold is it outside", "weather", {"city": None}),
    ("what's the temperature outside", "weather", {"city": None}),
    ("give me the forecast", "weather", {"city": None}),
])
def test_command_matches(text, kind, extra):
    intent = intents.match(text)
    assert intent is not None and intent.kind == kind
    assert {"city": intent.city, "emotion": intent.emotion} == {
        "city": extra.get("city"), "emotion": extra.get("emotion"),
    }


@pytest.mark.parametrize("text", [
    "che tempo ci vuole per cuocere la pasta",  # a question about time, not the weather
    "what time is it in Tokyo",  # the time has no city
    "make a face",
    "tell me a happy face story",
    "what's the weather like on Mars",  # "on", not "in"
    "go to sleep and wake me at seven",
    "ciao",
    "che tempo ci vuole per cuocere la pasta",
    "quanti gradi deve avere il forno",
    "how long does it take",
    "what temperature should the oven be",
    "what time is it in Tokyo",
    "go to sleep and wake me at seven",
    "vai a dormire e svegliami alle sette",
    "what's the weather like on Mars",
])
def test_other_sentences_go_to_the_model(text):
    assert intents.match(text) is None


@pytest.mark.parametrize("text, day", [
    ("che tempo fa", "today"),
    ("che tempo fa oggi", "today"),
    ("che tempo fa domani", "tomorrow"),
    ("will it rain tomorrow", "tomorrow"),
    ("che tempo fa dopodomani", "unsupported"),
    ("what's the weather next week", "unsupported"),
    ("che tempo fa lunedì a Roma", "unsupported"),
])
def test_weather_day(text, day):
    assert intents.match(text).day == day


def test_city_skips_time_words():
    assert intents.match("che tempo fa a Napoli domani").city == "napoli"
    assert intents.match("what's the weather like today in San Marino").city == "san marino"
    assert intents.match("che tempo fa a Roma per favore").city == "roma"


def test_sleep_and_time_limit_extra_words():
    assert intents.match("uno due tre quattro cinque sei sette vai a dormire") is None
    assert intents.match("vai a dormire uno due tre quattro cinque sei") is not None


@pytest.mark.parametrize("text", ["Grazie!", "Grazie mille, Tha", "Ok, a posto così", "Thank you very much", "Bye bye", "Ciao ciao"])
def test_thanks_and_bye(text):
    assert intents.match(text).kind == "thanks"


@pytest.mark.parametrize("text", ["grazie, e domani?", "how do you say thank you in French", "ciao"])
def test_thanks_inside_a_question_goes_on(text):
    found = intents.match(text)
    assert found is None or found.kind != "thanks"


@pytest.mark.parametrize("text,day,city", [
    ("che tempo porta domani", "tomorrow", None), ("che tempo porta domani a Roma", "tomorrow", "roma"),
    ("che tempo avremo oggi", "today", None), ("che tempo ci aspetta domani", "tomorrow", None),
    ("che tempo fa a Milano", "today", "milano"),
])
def test_che_tempo_with_any_verb(text, day, city):
    found = intents.match(text)
    assert (found.kind, found.day, found.city) == ("weather", day, city)


@pytest.mark.parametrize("text", ["che tempo ci vuole per cuocere la pasta", "che tempo di cottura ha il riso"])
def test_che_tempo_about_duration_goes_to_the_model(text):
    assert intents.match(text) is None
