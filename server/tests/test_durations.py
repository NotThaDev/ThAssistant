import pytest

from app import durations


@pytest.mark.parametrize("language", ["en", "it"])
def test_what_it_says_it_also_understands(language):
    for seconds in (1, 59, 60, 61, 90, 3600, 3661, 7325, 86400):
        assert durations.parse(durations.say(seconds, language)) == seconds


def test_say():
    assert durations.say(90, "en") == "1 minute and 30 seconds"
    assert durations.say(3600, "it") == "1 ora"


@pytest.mark.parametrize("text", ["", "minuti", "dieci", "dieci minuti dopo", "e dieci minuti", "10 minuti e"])
def test_not_a_length(text):
    assert durations.parse(text) is None
