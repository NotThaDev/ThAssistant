from datetime import date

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
    ("che tempo fa", 0),
    ("che tempo fa oggi", 0),
    ("che tempo fa domani", 1),
    ("will it rain tomorrow", 1),
    ("che tempo fa dopodomani", 2),
    ("what's the weather the day after tomorrow", 2),
    ("Che tempo porta il 30?", 3),
    ("che tempo fa il 30 dicembre", 3),
    ("piove mercoledì 30", 3),
    ("what's the weather on the 30th", 3),
    ("weather on December 30th", 3),
    ("meteo per il 2", 6),  # already past this month: the next one
    ("meteo del primo gennaio", 5),
    ("che tempo fa lunedì a Roma", 1),
    ("will it rain on Friday", 5),
    ("che tempo fa domenica", 7),  # today is a Sunday: the next one
    ("che tempo fa sabato prossimo", 6),
    ("che tempo fa il 20", intents.UNSUPPORTED_DAY),  # 24 days away
    ("che tempo fa il 30 febbraio", intents.UNSUPPORTED_DAY),
    ("what's the weather next week", intents.UNSUPPORTED_DAY),
    ("che tempo fa nel weekend", intents.UNSUPPORTED_DAY),
])
def test_weather_day(text, day):
    assert intents.match(text, date(2026, 12, 27)).day == day


@pytest.mark.parametrize("text", [
    "che tempo porta il 30 a Milano", "che tempo fa a Milano il 30", "meteo a Milano per mercoledì",
    "what's the weather in Milan on the 30th", "will it rain on Wednesday in Milan",
])
def test_city_with_a_date(text):
    found = intents.match(text, date(2026, 12, 27))
    assert (found.day, found.city) == (3, "milan" if "Milan " in text + " " else "milano")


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
    ("che tempo porta domani", 1, None), ("che tempo porta domani a Roma", 1, "roma"),
    ("che tempo avremo oggi", 0, None), ("che tempo ci aspetta domani", 1, None),
    ("che tempo fa a Milano", 0, "milano"),
])
def test_che_tempo_with_any_verb(text, day, city):
    found = intents.match(text)
    assert (found.kind, found.day, found.city) == ("weather", day, city)


@pytest.mark.parametrize("text", ["che tempo ci vuole per cuocere la pasta", "che tempo di cottura ha il riso"])
def test_che_tempo_about_duration_goes_to_the_model(text):
    assert intents.match(text) is None


@pytest.mark.parametrize("text", [
    "meteo dashboard", "Meteo Dashboard!", "dashboard meteo", "mostra la dashboard del meteo", "mostrami il meteo",
    "Mostre il meteo",
    "fammi vedere il meteo per favore", "show the weather dashboard", "weather dashboard",
])
def test_show_weather_dashboard(text):
    assert intents.match(text) == intents.Intent("weather", day=0, by_name=True)


@pytest.mark.parametrize("text", [
    "mostra l'orologio", "dashboard dell'orologio", "show me the clock", "mostrami l'ora", "Mostrami l'ora!",
    "jarvis fammi vedere l'orario", "show me the time",
])
def test_show_clock_dashboard(text):
    assert intents.match(text) == intents.Intent("time", by_name=True)


@pytest.mark.parametrize("text", ["dimmi l'ora", "che ore sono", "tell me the time"])
def test_time_question_is_not_a_dashboard_by_name(text):
    assert intents.match(text) == intents.Intent("time")


@pytest.mark.parametrize("text", ["dimmi l'ora di Tokyo", "mostrami l'ora di Tokyo", "tell me the time in Tokyo"])
def test_time_somewhere_else_goes_to_the_model(text):
    assert intents.match(text) is None


@pytest.mark.parametrize("text", ["mostra il timer", "Mostre il timer.", "Mostro il timer", "timer dashboard", "open the timer"])
def test_show_timer_dashboard(text):
    assert intents.match(text) == intents.Intent("timer", by_name=True)


@pytest.mark.parametrize("text", [
    "chiudi il meteo", "nascondi l'orologio", "chiudi la dashboard", "jarvis close the weather", "hide the screen",
])
def test_close_dashboard(text):
    assert intents.match(text) == intents.Intent("close")


@pytest.mark.parametrize("text", ["chiudi il timer", "close the timer"])
def test_timer_commands_go_to_the_model(text):
    assert intents.match(text) is None


def test_weather_in_a_city_is_still_a_question():
    assert intents.match("show me the weather in Milan") == intents.Intent("weather", city="milan", day=0)


@pytest.mark.parametrize("text, seconds", [
    ("Metti un timer di 30 secondi", 30), ("jarvis imposta un timer di dieci minuti per favore", 600),
    ("timer 5 minuti", 300), ("metti un timer di un'ora e mezza", 5400), ("metti un timer da mezz'ora", 1800),
    ("puoi mettere un timer di un quarto d'ora", 900), ("avvia un timer di 1 ora e 20 minuti", 4800),
    ("timer di un minuto e mezzo", 90), ("metti un timer di ventotto minuti", 1680),
    ("Imposto un timer di un'ora e mezza.", 5400),
    ("Set a timer for ten seconds.", 10), ("set a 5-minute timer", 300), ("start a timer for twenty five minutes", 1500),
    ("set a timer for half an hour", 1800), ("set a timer for an hour and a half", 5400), ("timer for 24 hours", 86400),
])
def test_set_timer(text, seconds):
    assert intents.match(text) == intents.Intent("set_timer", seconds=seconds)


@pytest.mark.parametrize("text", [
    "ferma il timer", "Annulla il timer!", "jarvis cancella il timer per favore", "puoi fermare il timer",
    "stop the timer", "cancel timer",
])
def test_cancel_timer(text):
    assert intents.match(text) == intents.Intent("cancel_timer")


@pytest.mark.parametrize("text", [
    "metti un timer", "metti un timer per la pasta", "metti un timer di 10 minuti e poi raccontami una storia",
    "timer di 0 secondi", "set a timer for 25 hours", "metti un timer di 1.5 ore", "quanto manca al timer",
    "chiudi il timer", "non fermare il timer",
])
def test_other_timer_sentences_go_to_the_model(text):
    assert intents.match(text) is None


@pytest.mark.parametrize("text, by_name", [
    ("show usage", True),
    ("show the ai usage", True),
    ("usage dashboard", True),
    ("show me the costs", True),
    ("Mostrami i consumi dell'AI.", True),
    ("mostrami l'uso dell'intelligenza artificiale", True),
    ("mostrami i consumi dei token", True),
    ("apri i costi", True),
    ("mostrami i token", True),
    ("dashboard dei consumi ai", True),
    ("mostrami la dashboard dei costi", True),
    ("mostrami la dashboard dell'ai", True),
    ("Show the AI usage, please", True),
    ("tha mostrami i costi per favore", True),
    ("how much have i spent", False),
    ("how much have i spent today", False),
    ("how many tokens have i used this month", False),
    ("how many requests have i used", False),
    ("quanto ho speso", False),
    ("quanto ho consumato di ai questo mese", False),
    ("Quando ho speso oggi?", False),
    ("quanto mi costa l'AI", False),
    ("quanto consuma l'ai", False),
    ("quanti token hai consumato oggi", False),
    ("how much does the ai cost", False),
    ("quanti token ho usato", False),
    ("quante richieste ho usato oggi", False),
    ("oggi quanto ho speso", False),
    ("quanto ho speso oggi", False),
    ("jarvis quanto ho speso questo mese", False),
])
def test_usage_matches(text, by_name):
    assert intents.match(text) == intents.Intent("usage", by_name=by_name)


@pytest.mark.parametrize("text", ["close the usage", "chiudi i consumi", "chiudi i costi"])
def test_usage_is_closed(text):
    assert intents.match(text) == intents.Intent("close")


@pytest.mark.parametrize("text", [
    "quanto ho speso al supermercato",
    "quanto costa la scheda",
    "quanto ho consumato",
    "quanto tempo ci vuole",
    "show usage of the word",
])
def test_usage_non_matches(text):
    intent = intents.match(text)
    assert intent is None or intent.kind != "usage"


@pytest.mark.parametrize("misheard, correct", [
    ("Mostro interesse per il meteo di Marte", "Mostra interesse per il meteo di Marte"),
    ("Abbasso un po' il volume.", "Abbassa un po' il volume."),
])
def test_misheard_verb_gives_the_same_result(misheard, correct):
    assert intents.match(misheard) == intents.match(correct)


@pytest.mark.parametrize("text", ["Dimmilo ora.", "dimmilo ora per favore", "Thavis, dimmilo ora"])
def test_dimmilo_ora_is_the_time_question(text):
    assert intents.match(text) == intents.match("Dimmi l'ora")


@pytest.mark.parametrize("text", ["Se lo sai dimmilo ora", "Dimmilo ora che hai finito"])
def test_dimmilo_ora_inside_a_sentence_goes_on(text):
    assert intents.match(text) is None


@pytest.mark.parametrize("text", ["buonanotte, spegni il computer", "good night, shut down the studio", "buonanotte, riavvia il pc"])
def test_computer_sentences_go_to_the_model(text):
    assert intents.match(text, computers=["MacBook", "Studio"]) is None


@pytest.mark.parametrize("text", ["buonanotte, spegni il computer", "good night, shut down the studio"])
def test_without_a_paired_computer_the_fixed_rules_apply(text):
    assert intents.match(text) == intents.Intent("sleep")


def test_a_computer_name_matches_whole_words_only():
    assert intents.match("good night", computers=["Studio"]) == intents.Intent("sleep")
    assert intents.match("good night", computers=["Stu"]) == intents.Intent("sleep")
    assert intents.match("time to sleep", computers=["MacBook Pro"]) == intents.Intent("sleep")


@pytest.mark.parametrize("text, answer", [
    ("sì", True), ("Sì!", True), ("si", True), ("sì grazie", True), ("sì certo", True), ("certo", True),
    ("conferma", True), ("confermo", True), ("sì confermo", True), ("procedi", True), ("vai", True),
    ("ok", True), ("va bene", True), ("yes", True), ("Yeah.", True), ("yep", True), ("yes please", True),
    ("sure", True), ("confirm", True), ("go ahead", True), ("do it", True),
    ("no", False), ("no grazie", False), ("annulla", False), ("lascia stare", False), ("lascia perdere", False),
    ("non farlo", False), ("fermo", False), ("stop", False), ("cancel", False), ("never mind", False),
    ("don't", False), ("do not", False),
    ("sì, spegni il mac", None), ("yes shut it down", None), ("forse", None), ("", None), ("ciao", None),
    ("tha sì", None), ("no, aspetta", None),
])
def test_answer(text, answer):
    assert intents.answer(text) is answer
