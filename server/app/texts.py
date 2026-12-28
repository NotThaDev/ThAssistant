"""Everything the user hears or reads, per language. The system prompts also tell the model which language to answer in."""

TEXTS = {
    "en": {
        "system_prompt": (
            "You are Tha, a small desk companion with a face on a display. "
            "Always answer in English, even when the user speaks another language, in one to three short, friendly sentences. "
            "Your text is read aloud: no markdown, lists or emoji. Start with a short sentence of a few words. "
            "Use the tools when they help. "
            "For weather questions, call get_weather: the weather then appears on the screen by itself. "
            "For a timer, convert the time to seconds and call the timer tool. If a tool answers with an error, tell the user. "
            "Never say you did something without calling the tool."
        ),
        "fallback": "Sorry, I didn't catch that. Can you repeat?",
        "generic_error": "Something went wrong. Please try again.",
        "alert_status": "Error",
        "missing_key": "I don't have an AI key yet. Add one in the settings.",
        "rejected_key": "The AI key is not valid.",
        "rate_limited": "I've reached the request limit. Please try again later.",
        "unreachable": "I can't reach the AI service.",
        "pairing": "Pair me from the web page. Code: {code}",
        "time": "It is {time}.",
        "weather": "In {city}: {cond}, {temp} degrees, high {max}, low {min}, chance of rain {rain} percent.",
        "weather_tomorrow": "Tomorrow in {city}: {cond}, high {max}, low {min}, chance of rain {rain} percent.",
        "weather_error": "I can't get the weather right now.",
        "weather_city": "I can't find the city {city}.",
        "weather_days": "I can only give the weather for one day, up to 14 days from now.",
        "goodnight": "Goodnight!",
        "welcome": "You're welcome!",
        "face": "Here you go!",
        "no_face_tool": "I can't change my face on this device.",
        "day_today": "Today",
        "day_tomorrow": "Tomorrow",
        "weekdays": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "weather_day": "{day} in {city}: {cond}, high {max}, low {min}, chance of rain {rain} percent.",
        "closed": "Done!",
        "timer_shown": "Here you go!",
        "no_timer": "No timer is running.",
        "timer_set": "Timer set for {length}.",
        "timer_cancelled": "Timer cancelled.",
        "timer_running": "A timer is already running, {length} left.",
        "usage_title": "AI usage",
        "usage_today_col": "Today",
        "usage_month_col": "This month",
        "usage_label_requests": "Requests",
        "usage_label_tokens": "Tokens",
        "usage_label_cost": "Cost",
        "usage_na": "n/a",
        "usage_no_month": "No requests yet this month.",
        "usage_today_none": "Today no requests.",
        "usage_today": "Today {n} requests",
        "usage_today_one": "Today 1 request",
        "usage_month": "This month {n}",
        "usage_cost_for": "for {cost}",
        "usage_cost_least": "at least {cost}",
        "usage_cent_less": "less than one cent",
        "usage_cent_one": "1 cent",
        "usage_cent_many": "{n} cents",
        "usage_dollars": "{d} dollars",
    },
    "it": {
        "system_prompt": (
            "Sei Tha, un piccolo compagno da scrivania con una faccia su un display. "
            "Rispondi sempre in italiano, in una o tre frasi brevi e amichevoli. "
            "Il tuo testo viene letto ad alta voce: niente markdown, elenchi o emoji. Inizia con una frase breve, di poche parole. "
            "Usa gli strumenti quando sono utili. "
            "Per domande sul meteo chiama get_weather: il meteo appare da solo sullo schermo. "
            "Per un timer, converti il tempo in secondi e chiama lo strumento del timer. Se uno strumento risponde con un errore, dillo all'utente. "
            "Non dire mai di aver fatto qualcosa senza aver chiamato lo strumento. "
            "Anche se l'utente ti parla in un'altra lingua, rispondi sempre in italiano."
        ),
        "fallback": "Scusa, non ho capito. Puoi ripetere?",
        "generic_error": "Qualcosa è andato storto. Riprova.",
        "alert_status": "Errore",
        "missing_key": "Non ho ancora una chiave per l'intelligenza artificiale. Aggiungila nella configurazione.",
        "rejected_key": "La chiave dell'intelligenza artificiale non è valida.",
        "rate_limited": "Ho raggiunto il limite di richieste. Riprova più tardi.",
        "unreachable": "Non riesco a contattare l'intelligenza artificiale.",
        "pairing": "Abbinami dalla pagina web. Codice: {code}",
        "time": "Sono le {time}.",
        "weather": "A {city}: {cond}, {temp} gradi, massima {max}, minima {min}, probabilità di pioggia {rain} per cento.",
        "weather_tomorrow": "Domani a {city}: {cond}, massima {max}, minima {min}, probabilità di pioggia {rain} per cento.",
        "weather_error": "Non riesco a leggere il meteo adesso.",
        "weather_city": "Non trovo la città {city}.",
        "weather_days": "Posso dare il meteo di un giorno preciso, fino a 14 giorni da oggi.",
        "goodnight": "Buonanotte!",
        "welcome": "Prego!",
        "face": "Ecco!",
        "no_face_tool": "Non posso cambiare faccia su questo dispositivo.",
        "day_today": "Oggi",
        "day_tomorrow": "Domani",
        "weekdays": ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"],
        "weather_day": "{day} a {city}: {cond}, massima {max}, minima {min}, probabilità di pioggia {rain} per cento.",
        "closed": "Fatto!",
        "timer_shown": "Ecco!",
        "no_timer": "Non c'è nessun timer attivo.",
        "timer_set": "Timer impostato: {length}.",
        "timer_cancelled": "Timer annullato.",
        "timer_running": "C'è già un timer attivo, mancano {length}.",
        "usage_title": "Consumi AI",
        "usage_today_col": "Oggi",
        "usage_month_col": "Questo mese",
        "usage_label_requests": "Richieste",
        "usage_label_tokens": "Token",
        "usage_label_cost": "Costo",
        "usage_na": "n.d.",
        "usage_no_month": "Questo mese ancora nessuna richiesta.",
        "usage_today_none": "Oggi nessuna richiesta.",
        "usage_today": "Oggi {n} richieste",
        "usage_today_one": "Oggi 1 richiesta",
        "usage_month": "Questo mese {n}",
        "usage_cost_for": "per {cost}",
        "usage_cost_least": "almeno {cost}",
        "usage_cent_less": "meno di un centesimo",
        "usage_cent_one": "1 centesimo",
        "usage_cent_many": "{n} centesimi",
        "usage_dollars": "{d} dollari",
    },
}
