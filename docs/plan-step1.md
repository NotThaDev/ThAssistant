# Step 1: server vocale "Tha"

Obiettivo: un client da PC manda un WAV, riceve la risposta parlata di Tha e le tool call. Nessuna scheda.

## Roadmap
1. **Server vocale + Postgres** (questo piano)
2. Pagina web: login, provider/modello, API key, storico, utilizzo, warning se manca la key
3. Firmware: audio, connessione, NPC
4. Tool e dashboard sulla scheda
5. Wake word "Ehi Tha" (fissa, non configurabile)

## Decisioni
- Un solo processo Python 3.13: FastAPI + uvicorn. Espone il WebSocket ora, la pagina web allo step 2, l'endpoint OTA allo step 3.
- Protocollo xiaozhi nativo, binario v1: frame Opus grezzi. Dalla scheda 16 kHz mono 60 ms, verso la scheda 24 kHz mono 60 ms.
- MCP: flusso legacy `2024-11-05` (`initialize`, `tools/list`, `tools/call`). La scheda è il server MCP, noi il client.
- Opus e resampling con PyAV, già dipendenza di faster-whisper (provato su arm64 con pacchetti grezzi da 60 ms). Il decoder esce sempre a 48 kHz: si ricampiona a 16 kHz. Encoder con `application=voip`.
- VAD: Silero incluso in faster-whisper (`faster_whisper.vad`), con `min_silence_duration_ms=800` (il default è 2000).
- STT con `vad_filter=True`, e saltato se il VAD non trova parlato: sul silenzio Whisper inventa frasi come "Sottotitoli e revisione a cura di QTSS".
- LLM: client `openai` con `base_url` configurabile. Default Groq, `openai/gpt-oss-120b`.
- Config: valore nel DB, altrimenti `.env`. L'API key nel DB è cifrata (Fernet, `SECRET_KEY` in `.env`).
- Memoria persistente: tutti i messaggi in Postgres, compresi i risultati dei tool. Al modello vanno circa gli ultimi 20 del dispositivo, tagliati in modo che il primo sia sempre un messaggio `user`: una tool call separata dal suo risultato fa rispondere 400.
- Il server è pubblicato solo su `127.0.0.1`, Postgres non è pubblicato. Le connessioni WebSocket con header `Origin` sono rifiutate, perché una pagina web aperta nel browser può raggiungere localhost. Token del dispositivo ed esposizione in LAN: step 3.

## File (tutti in `server/`)
| File | Contenuto |
|---|---|
| `docker-compose.yml` | servizi `server` e `db` (postgres), volumi `pgdata` e `models`, healthcheck del DB |
| `Dockerfile`, `requirements.txt` | immagine python 3.13-slim, versioni bloccate |
| `.env.example` | tutte le variabili, senza segreti |
| `app/config.py` | legge env; `get_llm_config()` = DB, poi env |
| `app/db.py` | psycopg async, `CREATE TABLE IF NOT EXISTS`, cifratura |
| `app/audio.py` | encode/decode Opus, resample, rilevamento fine frase |
| `app/stt.py`, `app/tts.py` | faster-whisper e Piper |
| `app/llm.py` | ciclo LLM + tool, errori tipizzati |
| `app/mcp.py` | client MCP verso il dispositivo |
| `app/weather.py` | tool server `get_weather` (Open-Meteo) |
| `app/session.py` | sessione WebSocket e pipeline |
| `app/main.py` | FastAPI: `/xiaozhi/v1/` (WebSocket), `/health` |
| `client/test_client.py` | finta scheda: manda un WAV, salva la risposta, stampa le tool call |
| `tests/` | pytest |

## Schema DB
- `settings(key text primary key, value text not null)`; chiavi: `llm_base_url`, `llm_model`, `llm_api_key` (cifrata)
- `messages(id bigserial, device_id text, role text, content text null, tool_calls jsonb null, tool_call_id text null, created_at timestamptz default now())`
- `llm_usage(id bigserial, created_at, model text, prompt_tokens int, completion_tokens int, remaining_requests int null)`; `remaining_requests` viene dall'header `x-ratelimit-remaining-requests`

## Variabili `.env`
`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `SECRET_KEY`, `POSTGRES_PASSWORD`, `PIPER_VOICE`, `WEATHER_CITY`, `WEATHER_LAT`, `WEATHER_LON`

`.env.example` riporta il comando per generare `SECRET_KEY` (chiave Fernet).

## Flusso di una frase
1. Il client apre il WebSocket e manda `hello`. Il server risponde con `transport: "websocket"`, `session_id` e audio a 24 kHz, `frame_duration: 60`.
2. In background il server fa `initialize` e `tools/list`, seguendo `nextCursor`, con id interi. Se fallisce, la voce funziona lo stesso senza tool del dispositivo.
3. `listen start`: il server accumula l'audio. La fine della frase dipende dal modo:
   - `auto` e `realtime`: 800 ms di silenzio dopo il parlato
   - `manual`: solo `listen stop`
   - sempre: 30 s al massimo
4. Dalla fine della frase l'audio in arrivo viene scartato. Si riascolta:
   - in `auto`: al prossimo `listen start`
   - in `realtime`: dopo `tts stop`
   - dopo un testo vuoto: subito, perché la scheda è già in ascolto e non manda un nuovo `listen start`
5. STT, poi invio di `stt` con il testo.
6. LLM con i tool del dispositivo più `get_weather`, massimo 3 giri. I nomi MCP con il punto (`self.x.y`) diventano `self_x_y` per l'API OpenAI, con mappa inversa. Un errore JSON-RPC diventa il risultato del tool.
7. `tts start`, poi per ogni frase `sentence_start` e i frame Opus, poi `tts stop`. La scheda scarta l'audio fuori da `tts start`/`tts stop`.
8. Frame a ritmo reale: uno ogni 60 ms, 5 di anticipo, con un solo orologio per tutta la risposta. La coda della scheda tiene 20 frame, il buffer iniziale 8.
9. `abort` ferma TTS e pipeline e riceve **sempre** `tts stop`: senza, la scheda resta nello stato "parla".
10. Sessione senza parlato per 60 s: il server chiude il WebSocket e la scheda torna in attesa.

### Concorrenza
- Un solo lettore del socket. La pipeline è un task separato e cancellabile, altrimenti l'attesa di una risposta MCP blocca la lettura della risposta stessa.
- Scritture sul socket protette da un lock. Timeout di 5 s sulle chiamate MCP, di 20 s sull'LLM.
- STT, TTS e VAD sono bloccanti: `asyncio.to_thread`, con un lock per ciascun modello.

## Errori
Casi: key mancante, key rifiutata (401), limite raggiunto (429), rete o timeout.

- Alert: `{"type":"alert","status":"Errore","message":"...","emotion":"error"}`.
- La scheda azzera faccia e messaggio ogni volta che entra in ascolto. Quindi l'errore resta memorizzato nella sessione e l'alert viene rimandato dopo ogni `listen start`, finché una risposta va a buon fine.
- Frase fissa detta da Piper, senza LLM, dentro `tts start`/`tts stop`. Con key mancante viene detta una volta sola per sessione: in `auto` la scheda torna subito in ascolto e si creerebbe un ciclo infinito.
- Lo step 3 disegna la faccia di errore su `emotion=error`. Se il server non è raggiungibile la scheda mostra "disconnesso".
- `/health` riporta `db` e `llm` (`ok` o `missing_key`): lo step 2 lo usa per il warning.
- Le API key non finiscono mai nei log.

## Tool finti nel client di test
`show_face(emotion)`, `show_dashboard(name)`, `set_timer(seconds)`, `cancel_timer()`. Il client li pubblica con `tools/list`, stampa le chiamate e risponde ok.

Il client deve comportarsi come la scheda vera, altrimenti nasconde i bug:
- manda l'audio a ritmo di 60 ms, con silenzio finale
- manda un nuovo `listen start` dopo `tts stop`
- scarta l'audio fuori da `tts start`/`tts stop`
- fallisce se la coda simulata supera 20 frame

## Task
1. **Prova di fattibilità**: fatta durante la validazione per installazione su arm64, Opus con PyAV e import (`piper_tts`; `piper` è deprecato). Restano la sintesi Piper reale e il modello Groq con i tool.
2. **Base**: Dockerfile, compose, `.env.example`, `.gitignore`, `config.py`, `db.py`, `/health`, download di Whisper e voci Piper nel volume `models`.
3. **Audio, STT, TTS**: con i WAV di esempio di Paola e Riccardo.
4. **LLM, MCP, meteo**.
5. **Sessione WebSocket + client di test**.
6. **Verifica**.

## Test
- pytest: giro Opus, fine frase, priorità DB su env, cifratura, mappa dei nomi tool, ciclo LLM con LLM finto, un caso per ogni errore, `abort`, testo vuoto, silenzio, finestra dello storico con tool call, rifiuto di `Origin`.
- Prova reale con Docker, Groq vero e WAV italiani generati con `say -v Alice` su macOS:
  1. "Ciao, come ti chiami?": risposta parlata, nomina Tha
  2. "Che tempo fa?": `get_weather` e `show_dashboard("meteo")`, con i dati detti a voce
  3. "Metti un timer di cinque minuti": `set_timer(300)`
  4. "Annulla il timer": `cancel_timer`
  5. Riavvio dei container, poi una domanda sulla conversazione precedente: Tha ricorda
  6. Senza key: alert dopo ogni `listen start`, frase di errore una sola volta, `/health` = `missing_key`
- Misura del tempo tra fine frase e primo audio.

## Fuori da questo step
Pagina web, endpoint OTA, token del dispositivo, streaming dell'LLM, interruzione a voce, memoria a lungo termine oltre gli ultimi 20 messaggi.
