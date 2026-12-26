# Kuber.AI Digital Gold Backend

Step 4 of 6: price, quote, confirm, ledger, SIP and chat.

**Payment is simulated.** Confirmed quotes and SIP instalments are recorded in the ledger. No real money moves and no real gold is bought.

```
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
make test
make verify
make run
```

API docs: http://localhost:8000/docs

```
curl -s -X POST localhost:8000/quotes -H 'Content-Type: application/json' \
  -d '{"user_id":"demo","amount_inr":"500.00"}'

curl -s -X POST localhost:8000/quotes/QUOTE_ID/confirm -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-1' -d '{"user_id":"demo"}'

curl -s localhost:8000/users/demo/ledger
```

## SIP

```
curl -s -X POST localhost:8000/sips -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: sip-1' \
  -d '{"user_id":"demo","amount_inr":"500.00","frequency":"monthly","day_of_month":31}'

curl -s -X POST 'localhost:8000/sips/run-due?as_of=YYYY-MM-DD'

curl -s -X POST localhost:8000/sips/SIP_ID/pause -H 'Content-Type: application/json' \
  -d '{"user_id":"demo"}'

curl -s localhost:8000/users/demo/sips
```

`pause`, `resume` and `cancel` take the same body. `as_of` defaults to today and cannot be in the past.

`docker compose up` starts the same app on port 8000.

## Chat

```
curl -s -X POST localhost:8000/chat -H 'Content-Type: application/json' \
  -d '{"user_id":"demo","message":"1000 ka gold le lo mere liye","message_id":"m1"}'

curl -s -X POST localhost:8000/chat -H 'Content-Type: application/json' \
  -d '{"user_id":"demo","message":"haan","message_id":"m2"}'
```

The response has `reply`, `intent`, `language`, `action`, `data` and `trace_id`.
`message_id` is optional; the same ID returns the saved response with no new effect.

- A buy message only creates a quote. A separate whole-message "yes" or "haan" records it,
  through the same code as `POST /quotes/{id}/confirm`.
- A SIP is proposed first and created after "yes". Nothing is charged until it is run.
- Any other request drops a waiting quote or proposal. A greeting or an unclear
  message keeps it.
- English and Hinglish are supported.

## Web app

Start the server (`docker compose up` or `make run`) and open http://localhost:8000.

- `/` shows the gold rate and asks for a user ID. This is not a login.
- `/dashboard` has the chat. A quote or SIP proposal appears as a card with Confirm and
  Cancel.
- Buy: quote by rupees or grams, see the breakup and expiry countdown, then confirm. The
  panel and the chat share one open quote per user. A still-valid quote is returned even
  while the price source is down, but the panel hides Confirm until the price is back.
- SIP: create with a review step, list, pause, resume, and cancel with a confirm step.
- Demo tools: run due SIPs for a chosen date. **This affects all users.** Results for
  other users are shown as "Another user".
- History: totals, transactions and SIP instalments, all as the API returns them.
- Payment is simulated. The pages are plain HTML, CSS and JavaScript in `app/static/`,
  with no build step or CDN. Light and dark mode follow your device.

`/chat` accepts an optional `confirm_ref`: the `quote_id` or `proposal_id` the customer
is looking at. A yes or no for a card that is no longer waiting changes nothing.

## Optional model (Gemini, OpenRouter, Meta)

Everything works with no key. Copy `.env.example` to `.env` and set the key and model
for each provider you want. `docker compose` reads `.env` itself; for `make run`,
export the variables first.

| Provider | Key | Model |
| --- | --- | --- |
| `gemini` | `GEMINI_API_KEY` | `GEMINI_MODEL` |
| `openrouter` | `OPENROUTER_API_KEY` | `OPENROUTER_MODEL` |
| `meta` | `META_API_KEY` | `META_MODEL` |

`LLM_PROVIDER` is tried first, then `LLM_FALLBACKS` in order. `none` turns the model
off, fallbacks included. A provider without both a key and a model is skipped. Each gets
4 s and the whole chain `LLM_TOTAL_TIMEOUT_SECONDS`. A timeout, HTTP error or unusable
reply moves to the next provider, then to rules and templates. The model only labels
unclear messages and words educational answers. Prompts are in `app/prompts/`.
When a key is set, chat text is sent to that provider.
`GET /health` shows the first usable provider.

## Logs

One JSON object per line goes to stdout and to `LOG_PATH` (`logs/app.jsonl`). Chat
text is logged; configured keys are redacted. Every response error and chat reply has a
`trace_id` that appears on its log lines. To rebuild one user's journey from the log:

```
python scripts/trace_user.py demo
docker compose exec api python scripts/trace_user.py demo --log /srv/logs/app.jsonl
```

## Settings

See `.env.example`. A bad value stops startup.
