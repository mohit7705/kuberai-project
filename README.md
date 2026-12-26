# Kuber.AI Digital Gold

A digital gold backend with a web app: price, quote and confirm, ledger, SIP, and chat in
English and Hinglish. It runs with no API keys.

**Payment is simulated.** Confirmed quotes and SIP instalments are recorded in the ledger.
No real money moves and no real gold is bought.

## Quick start

With Docker:

```
docker compose up --build
```

Open http://localhost:8000. No keys or `.env` file are needed. The database and the log are
kept in the `data` and `logs` volumes, so they survive `docker compose down`
(`docker compose down -v` deletes them).

```
make test      # the test suite, inside Docker
make verify    # the whole flow end to end, inside Docker
```

Without Docker (tested with Python 3.12 and 3.13):

```
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
make test-local
make verify-local
make run
```

`make verify` asks a question, quotes, confirms, replays the confirm, creates a monthly SIP
on day 31, charges its next three due dates, pauses it, then compares the ledger with the
log. It starts its own server on a temporary database, because run-due charges every user.
Your data is not touched. It exits non-zero on any mismatch.

## UI guide

- `/` shows the gold rate and asks for a user ID (letters, numbers, `_` or `-`, up to 64).
  This is not a login.
- `/dashboard` has four sections:
  - **Chat:** type or pick a prompt. A quote or SIP proposal appears as a card with Confirm
    and Cancel.
  - **Buy:** quote by rupees or grams, read the breakup and countdown, then confirm. The
    panel and the chat share one open quote per user.
  - **SIP:** create with a review step, list, pause, resume, and cancel with a confirm step.
  - **History:** totals, transactions and SIP instalments.
- **Demo tools** runs due SIPs for a chosen date. **It affects all users.** Other users'
  results are shown as "Another user".
- **Switch user** returns to the start page.

The pages are plain HTML, CSS and JavaScript in `app/static/`, with no build step or CDN.
Light and dark mode follow your device.

## Model providers (optional)

The model only labels unclear messages and words educational answers. It never decides an
amount or records a purchase. Prompts are in `app/prompts/`.

**When a key is set, chat text is sent to the chosen model provider.** Do not type private
information into the chat.

Copy `.env.example` to `.env` and set a key and a model for each provider you want.
`docker compose` reads `.env` itself. For `make run`, export it first:
`set -a; . ./.env; set +a`.

| `LLM_PROVIDER` | Key | Model | Tested with a real key |
| --- | --- | --- | --- |
| `gemini` | `GEMINI_API_KEY` | `GEMINI_MODEL` | No |
| `openrouter` | `OPENROUTER_API_KEY` | `OPENROUTER_MODEL` | No |
| `meta` | `META_API_KEY` | `META_MODEL` | No |

Request shapes and failure handling are tested with fake transports only.

- `LLM_PROVIDER` is tried first, then `LLM_FALLBACKS` in order.
- `LLM_PROVIDER=none` turns the model off, fallbacks included.
- A provider without both a key and a model is skipped.
- Each provider gets 4 s, and the whole chain `LLM_TOTAL_TIMEOUT_SECONDS`.

To try a key: start the app, open `/health` and check `llm_provider`, ask
"Should I buy gold now?", then look in the log for `llm_reply` (it worked) or
`llm_fallback` (its `error_code` says why not).

## Settings

A bad value stops startup. An unset or empty variable takes its default.

| Name | Default | Meaning |
| --- | --- | --- |
| `GOLD_RATE_INR` | `15000.00` | Rupees per gram before GST, for the static source |
| `PRICE_SOURCE` | `static` | `static` or `http` |
| `PRICE_URL` | empty | For `http`; returns `{"rate_inr_per_gram": "15000.00"}` |
| `PRICE_FAILURE` | `false` | `true` simulates a price outage |
| `PRICE_MAX_AGE_SECONDS` | `300` | How old a cached price may be during an outage |
| `QUOTE_TTL_SECONDS` | `300` | How long a quote can be confirmed |
| `MIN_ORDER_INR` | `10.00` | Smallest order, with GST |
| `MAX_ORDER_INR` | `200000.00` | Largest order, with GST |
| `ALLOW_TIME_TRAVEL` | `true` | Allow run-due for a future date (demo) |
| `DATABASE_PATH` | `data/kuber.db` | SQLite file; compose uses `/srv/data/kuber.db` |
| `LOG_PATH` | `logs/app.jsonl` | Log file; compose uses `/srv/logs/app.jsonl` |
| `LLM_PROVIDER` | `gemini` | `gemini`, `openrouter`, `meta` or `none` |
| `LLM_FALLBACKS` | empty | Comma list, for example `openrouter,meta` |
| `LLM_TOTAL_TIMEOUT_SECONDS` | `8` | Deadline for the whole provider chain |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | empty | Compose defaults the model to `gemini-3.5-flash-lite` |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | empty | No default model |
| `META_API_KEY`, `META_MODEL` | empty | For example `muse-spark-1.3` |

## API examples

Interactive docs: http://localhost:8000/docs (that page loads its scripts from a CDN).

```
curl -s localhost:8000/health
curl -s localhost:8000/price

curl -s -X POST localhost:8000/quotes -H 'Content-Type: application/json' \
  -d '{"user_id":"demo","amount_inr":"500.00"}'

# Use the quote_id from the answer above.
curl -s -X POST localhost:8000/quotes/QUOTE_ID/confirm -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-1' -d '{"user_id":"demo"}'

curl -s localhost:8000/users/demo/ledger
```

Send `"grams":"1"` instead of `amount_inr` to buy by weight. Money is always a string.

```
curl -s -X POST localhost:8000/sips -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: sip-1' \
  -d '{"user_id":"demo","amount_inr":"500.00","frequency":"monthly","day_of_month":31}'

# Charges every user's SIPs due today. Add ?as_of=YYYY-MM-DD for a later date.
curl -s -X POST localhost:8000/sips/run-due

# Use the sip_id from the create answer. resume and cancel take the same body.
curl -s -X POST localhost:8000/sips/SIP_ID/pause -H 'Content-Type: application/json' \
  -d '{"user_id":"demo"}'

curl -s localhost:8000/users/demo/sips
```

```
curl -s -X POST localhost:8000/chat -H 'Content-Type: application/json' \
  -d '{"user_id":"demo","message":"1000 ka gold le lo mere liye","message_id":"m1"}'

curl -s -X POST localhost:8000/chat -H 'Content-Type: application/json' \
  -d '{"user_id":"demo","message":"haan","message_id":"m2"}'
```

Chat answers have `reply`, `intent`, `language`, `action`, `data` and `trace_id`.

- A buy message only creates a quote. A separate whole-message "yes" or "haan" records it,
  through the same code as the confirm endpoint.
- A SIP is proposed first and created after "yes". Nothing is charged until it is run.
- `message_id` is optional; the same ID returns the saved answer with no new effect.
- `confirm_ref` is optional: the `quote_id` or `proposal_id` on the card being answered. A
  yes or no for a card that is no longer waiting changes nothing.

Errors look like `{"error":{"code":"...","message":"...","trace_id":"..."}}`.

## Architecture

```
browser (app/static) ──┐
                       ├─> FastAPI (app/main.py) ──> quotes.py, sips.py ──> ledger.py ──> SQLite
curl ──────────────────┘         │                        ▲
                                 └─> router.py (chat) ────┘
                                       ├─ parser.py    amounts and dates, by rules
                                       ├─ replies.py   fixed English and Hinglish replies
                                       └─ llm.py       optional model: labels and wording only
```

| File | Job |
| --- | --- |
| `money.py` | Exact rupee, gram and GST arithmetic |
| `price.py` | Price sources and the last-good cache |
| `schedule.py` | SIP due dates |
| `db.py`, `schema.sql` | Connections, one write transaction, table constraints |
| `obs.py` | JSON logs and trace IDs |
| `config.py`, `clock.py`, `errors.py` | Settings, IST time, error codes |

The browser, curl and chat use the same quote, confirm and SIP functions.

## Money rules

- Python `Decimal` in code and integers in storage (paise, and 0.0001 g). No floating point.
- A rupee amount includes 3% GST. Gold value = amount / 1.03, rounded half up to a paisa.
  GST = amount − gold value, so the two always add up.
- Grams = gold value / rate, rounded **down** to 0.0001 g. ₹500 at ₹15,000 per gram is
  ₹485.44 gold, ₹14.56 GST and 0.0323 g.
- Buying by grams credits exactly those grams. The gold value and then the total are rounded
  up to a paisa.
- A quote locks the rate until it expires. Confirm never reads the price again.
- A confirm needs an `Idempotency-Key`. A quote is charged at most once, whatever the key.
- A SIP instalment is charged at most once per due date, and never backdated.
- A monthly SIP on day 31 runs on the last day of a shorter month, and returns to 31 after.
- The ledger is append-only.

## Failure behaviour

| What fails | What happens |
| --- | --- |
| Price source | A price up to `PRICE_MAX_AGE_SECONDS` old is used. After that, new quotes get `PRICE_UNAVAILABLE`. An open quote can still be confirmed until it expires. |
| Price during run-due | The instalment is `PENDING_PRICE` and can be run again for that date. A run for a later date marks it `SKIPPED_PRICE`. |
| run-due not run on a due date | That instalment is `SKIPPED_MISSED`; it is not charged later. |
| Model timeout, HTTP error or bad reply | The next provider, then rules and templates. |
| Database busy for 5 s | `DATABASE_BUSY` (503). Retry the same request with the same key. |
| Crash between commit and log line | The missing purchase is logged as `purchase_recovered` at the next start. |
| Log file cannot be written | Reported on stderr. The purchase still succeeds. |
| Restart | Ledger, quotes, SIPs and pending chat confirmations are in SQLite. The cached price is lost. |

## Logs and tracing

One JSON object per line goes to stdout and to `LOG_PATH`. Chat text is logged; configured
keys are redacted. Every error and chat answer has a `trace_id` that appears on its log
lines. With no model key you will see `llm_disabled` warnings at startup; that is expected.

```
python scripts/trace_user.py demo
docker compose exec api python scripts/trace_user.py demo
```

## Assumptions

- One gold rate, in rupees per gram before GST. All dates and times are IST.
- The `user_id` sent by the client is trusted. There is no login.
- One open quote per user, shared by chat and the Buy panel.
- Confirming stands for a successful payment.

## Limitations

- No authentication, payment gateway, selling or redemption.
- run-due is called by hand or by an external scheduler.
- One server process is assumed for chat ordering.
- History is not paginated and the log is not rotated.

The full list is in [docs/UNFINISHED.md](docs/UNFINISHED.md). Also see the
[decision log](docs/DECISIONS_DRAFT.md), [AI disclosure](docs/AI_DISCLOSURE.md) and
[submission checklist](docs/SUBMISSION.md).
