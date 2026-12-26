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
])
def test_other_sentences_go_to_the_model(text):
    assert intents.match(text) is None
