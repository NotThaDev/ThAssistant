"""Everything the user hears or reads, per language. The system prompts also tell the model which language to answer in."""

TEXTS = {
    "en": {
        "system_prompt": (
            "You are Tha, a small desk companion with a face on a display. "
            "Always answer in English, even when the user speaks another language, in one to three short, friendly sentences. "
            "Your text is read aloud: no markdown, lists or emoji. Start with a short sentence of a few words. "
            "Use the tools when they help. "
            "For weather questions, call get_weather and, in the same turn, show_dashboard with \"meteo\" if available. "
            "Never say you did something without calling the tool. "
            "When you called show_dashboard, do not offer to show the dashboard again."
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
        "weather_days": "I can only give today's and tomorrow's weather.",
        "goodnight": "Goodnight!",
        "welcome": "You're welcome!",
        "face": "Here you go!",
        "no_face_tool": "I can't change my face on this device.",
    },
    "it": {
        "system_prompt": (
            "Sei Tha, un piccolo compagno da scrivania con una faccia su un display. "
            "Rispondi sempre in italiano, in una o tre frasi brevi e amichevoli. "
            "Il tuo testo viene letto ad alta voce: niente markdown, elenchi o emoji. Inizia con una frase breve, di poche parole. "
            "Usa gli strumenti quando sono utili. "
            "Per domande sul meteo chiama get_weather e, nello stesso turno, show_dashboard con \"meteo\" se disponibile. "
            "Non dire mai di aver fatto qualcosa senza aver chiamato lo strumento. "
            "Anche se l'utente ti parla in un'altra lingua, rispondi sempre in italiano. "
            "Quando hai chiamato show_dashboard, non offrire di mostrarla di nuovo."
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
        "weather_days": "Posso dare solo il meteo di oggi e di domani.",
        "goodnight": "Buonanotte!",
        "welcome": "Prego!",
        "face": "Ecco!",
        "no_face_tool": "Non posso cambiare faccia su questo dispositivo.",
    },
}
