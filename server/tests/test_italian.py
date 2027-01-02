import pytest

from app import italian


@pytest.mark.parametrize("text", [
    "Quanto sto spendendo?", "Chi ha scritto i Promessi Sposi?", "Apri Netflix", "Metti in pausa Spotify", "Dov'è Porto?",
    "Com’è il tempo?", "Metti Shape of You", "Che film hanno fatto con Roberto Benigni?", "Volume massimo", "Barzelletta.",
    "Entrare nel ritardo di me.",  # wrong, but Italian: nothing here can know
    "Netflix", "Milano", "Ok", "Quanto fa 12 per 8?", "42", "",
])
def test_italian_and_doubts_are_accepted(text):
    assert italian.possible(text)


@pytest.mark.parametrize("text", [
    "Get a song.", "Fair made time.", "The battle.", "Give it a comment.", "I don't have a chip.", "What's a possible picture?",
    "Anyways.", "Uh", "Que está embocado.", "É um modo amigo, ela te assume.", "Фермай таймер.", "Фермай", "Henry Takita High",
])
def test_other_languages_are_refused(text):
    assert not italian.possible(text)
