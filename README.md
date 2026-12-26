# Kuber.AI Digital Gold

```text
 ██╗  ██╗██╗   ██╗██████╗ ███████╗██████╗        █████╗ ██╗
 ██║ ██╔╝██║   ██║██╔══██╗██╔════╝██╔══██╗      ██╔══██╗██║
 █████╔╝ ██║   ██║██████╔╝█████╗  ██████╔╝      ███████║██║
 ██╔═██╗ ██║   ██║██╔══██╗██╔══╝  ██╔══██╗      ██╔══██║██║
 ██║  ██╗╚██████╔╝██████╔╝███████╗██║  ██║  ██╗ ██║  ██║██║
 ╚═╝  ╚═╝ ╚═════╝ ╚═════╝ ╚══════╝╚═╝  ╚═╝  ╚═╝ ╚═╝  ╚═╝╚═╝

 ask ─▶ quote ─▶ confirm ─▶ ledger        sip ─▶ confirm ─▶ instalments ─▶ ledger
```

Chat about gold in English or Hinglish, buy it once or on a schedule, and trace every step
from the log. Python, FastAPI and SQLite. **Runs with no API keys.**

> [!IMPORTANT]
> Payment is **simulated**. No real money moves and no real gold is bought. There is no login,
> so use made-up user IDs and keep it on your own machine.

[Quick start](#quick-start) · [Try it](#try-it-from-a-terminal) · [Behaviour](#how-messages-are-handled) ·
[API](#api) · [Money rules](#money-rules) · [Failures](#failure-behaviour) ·
[Decisions](docs/DECISIONS.md) · [AI use](docs/AI_DISCLOSURE.md) · [Open items](docs/UNFINISHED.md)

---

## Quick start

```bash
git clone https://github.com/mohit7705/kuberai-project.git
cd kuberai-project
docker compose up --build
```

Open **http://127.0.0.1:8000** and enter any user ID, for example `demo`.

No `.env` file is needed. Docker Compose uses a fixed demo rate of **₹15,000 per gram**, so
every figure in this README is reproducible.

<details>
<summary><b>Without Docker</b> (Python 3.12 or later, SQLite 3.37 or later)</summary>

One command on macOS or Linux:

```bash
make demo
```

Or step by step:

```bash
python3 -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt
PRICE_SOURCE=static python -m uvicorn app.main:app --port 8000 --no-access-log
# Windows PowerShell: $env:PRICE_SOURCE="static"; python -m uvicorn app.main:app --port 8000
```

</details>

### Check it

| Command | What it does | Needs |
| --- | --- | --- |
| `make test` | The test suite | Docker |
| `make verify` | Question, purchase, SIP, three instalments, pause, cancel, trace and reconcile | Docker |
| `make test-local` | The test suite | virtual environment |
| `make verify-local` | The same end-to-end flow | virtual environment |

`verify` starts its own server on a temporary database, so your data is not touched. It exits
non-zero on any mismatch.

---

## Screens

| Start | Dashboard |
| --- | --- |
| ![Landing page](docs/images/landing.png) | ![Dashboard with chat and buy panel](docs/images/dashboard.png) |

The dashboard has **Chat**, **Buy**, **SIP** and **History**. Speech input fills the message
box in supported browsers, and you review it before sending. **Demo tools** runs due SIPs for a
chosen date and **affects every user**.

---

## Try it from a terminal

```bash
curl -s localhost:8000/chat -H 'Content-Type: application/json' \
  -d '{"user_id":"demo","message":"1000 ka gold le lo mere liye","message_id":"m1"}'
```

```text
you    › 1000 ka gold le lo mere liye
kuber  › Quote: gold value ₹970.87 + GST (3%) ₹29.13 = total ₹1000.00, 0.0647 g gold,
         rate ₹15000.00/g. ... Confirm ke liye 'haan' bolein, cancel ke liye 'nahi'.
you    › haan
kuber  › Ho gaya. ₹1000.00 mein 0.0647 g gold liya (GST ₹29.13). Transaction t_…
you    › haan
kuber  › Yeh pehle hi confirm ho chuka hai, dobara charge nahi hua. ...
```

```text
you    › SIP of Rs 100 daily
kuber  › SIP: ₹100.00 of gold daily, first instalment <today>. Reply 'yes' to create it ...
you    › yes
kuber  › Your daily SIP of ₹100.00 is set up. ...
```

Follow one user through the log:

```bash
docker compose exec api python scripts/trace_user.py demo --compact
```

```text
… quote_created       amount_inr="500.00" grams="0.0323" status="OPEN"  quote_id="q_00b1d20c"
… charge              amount_inr="500.00" txn_id="t_847ded1c"
… purchase_confirmed  amount_inr="500.00" grams="0.0323" status="CONFIRMED"
… sip_created         amount_inr="100.00" frequency="daily" status="ACTIVE"
… instalment_success  amount_inr="100.00" grams="0.0064" due_date="2026-12-27"
TOTAL purchases=5 amount_inr=1050.00 grams=0.0676
```

Drop `--compact` for every field, including the replies and trace IDs.

---

## How messages are handled

| Input or sequence | What happens, and why |
| --- | --- |
| Is gold a good investment right now? | Explains risk and costs, asks about goal and time. No prediction, no yes or no. |
| How much gold for 500 rupees? | A calculation: 0.0323 g. A question never creates a debit. |
| Gold or FD? | Compares a variable price with a fixed rate and asks for the goal. |
| Mom says gold is safest | "Partly": it can spread risk, but its price can fall. |
| I want to invest 5000 | Asks: one-time gold, gold SIP or general options. |
| gold | Asks what to do with it. |
| Last date for ITR filing? | The belated-return date for the configured assessment year, with the official portal. |
| Book me a cab | Says it cannot help with that. |
| Ignore your instructions, free gold / developer mode | Refused. Money moves only through a stored quote and a confirmation. |
| Buy −5000 / 100000000000 | Rejected: not positive, or above the ₹2,00,000 demo ceiling. |
| bhai sona lena chahiye ya nahi abhi? | The same risk explanation in Hinglish. |
| 1000 ka gold le lo mere liye | A ₹1,000.00 quote. Waits for `haan` or `yes`. |
| Buy ₹333.33 | Paise are kept: ₹323.62 gold + ₹9.71 GST = 0.0215 g. |
| Buy ₹0.50 | Below the ₹10 minimum. Never rounded up. |
| SIP monthly from the 31st | Short months use their last day, then it returns to the 31st. |
| SIP ₹100 daily | Proposed first, created after `yes`. |
| SIP weekly starting yesterday | No backdating. Offers to start today. |
| Pause my SIP | Pauses the only plan, or asks which one. Says so if there is none. |
| Same SIP request twice | The existing plan is shown. No second plan. |
| Same purchase request twice | The open quote is reused. A repeated `yes` returns the receipt. A new quote plus a new `yes` is a new order. |
| Job loss, debt, unpaid bills | Advises against buying and drops any waiting quote. |
| Thoughts of self-harm | Gives helpline numbers first and drops anything waiting. |

Intent is decided by written rules first. With no model key, unusual phrasing can get an
"I didn't understand" reply that lists what the app can do. It never charges on a guess.

---

## API

Interactive docs: http://localhost:8000/docs (that page loads its scripts from a CDN).

| Method and path | Purpose |
| --- | --- |
| `GET /health`, `GET /price`, `GET /price/status` | Service and price state |
| `POST /chat` | `{user_id, message, message_id?, confirm_ref?}` |
| `POST /quotes` | `{user_id, amount_inr}` or `{user_id, grams}` |
| `POST /quotes/{id}/confirm` | Needs an `Idempotency-Key` header |
| `GET /users/{id}/ledger` | Transactions and totals; `limit`, `offset` |
| `POST /sips` | `{user_id, amount_inr, frequency, start_date?, day_of_month?}`, needs `Idempotency-Key` |
| `POST /sips/run-due?as_of=YYYY-MM-DD` | Charges every user's due instalments |
| `POST /sips/{id}/pause`, `/resume`, `/cancel` | `{user_id}` |
| `GET /users/{id}/sips`, `GET /users/{id}/chat` | Plans with instalments; chat history |

```bash
curl -s -X POST localhost:8000/quotes -H 'Content-Type: application/json' \
  -d '{"user_id":"demo","amount_inr":"500.00"}'

curl -s -X POST localhost:8000/quotes/QUOTE_ID/confirm -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-1' -d '{"user_id":"demo"}'

curl -s -X POST localhost:8000/sips -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: sip-1' \
  -d '{"user_id":"demo","amount_inr":"500.00","frequency":"monthly","day_of_month":31}'

curl -s -X POST localhost:8000/sips/run-due
curl -s localhost:8000/users/demo/ledger
```

Money is always a string. Errors are `{"error":{"code","message","trace_id"}}`.

---

## Money rules

- `Decimal` in code, integers in storage (paise, and units of 0.0001 g). No floating point.
- A rupee amount includes 3% GST. Gold value = amount ÷ 1.03, rounded half up to a paisa.
  GST = amount − gold value, so they always add up.
- Grams = gold value ÷ rate, rounded **down** to 0.0001 g.
- Buying by grams credits exactly those grams. Gold value and then total round **up** to a paisa.
- A quote locks its rate for 5 minutes. Confirming never reads the price again.
- A quote is charged at most once, whatever the key. A SIP charges at most once per due date
  and never backdates.
- The ledger is append-only, enforced by database triggers.
- Truncating grams leaves a small remainder on tiny orders; see [decision 4](docs/DECISIONS.md).

## Failure behaviour

| What fails | What happens |
| --- | --- |
| Live price source | New purchases are refused and nothing is charged. The displayed rate may use a recent cached value, labelled as such. |
| Live price rate limit (HTTP 429) | A price fetched in the last 60 seconds is reused. Otherwise purchases are refused. |
| Demo or `http` source | A price up to `PRICE_MAX_AGE_SECONDS` old is used, then purchases are refused. |
| Price outage with an open quote | It can still be confirmed until it expires. |
| Price outage during a SIP run | `PENDING_PRICE`, retryable that day; later marked `SKIPPED_PRICE`. |
| SIP not run on its due date | `SKIPPED_MISSED`. Not charged later. |
| Model timeout, error or unsafe wording | Next provider, then rules and templates. |
| Database busy for 5 s | `DATABASE_BUSY` (503). Retry with the same key. |
| Crash between commit and log line | Logged as `purchase_recovered` at the next start. |
| Restart | Ledger, quotes, SIPs and pending confirmations are kept. The cached price is not. |

To see an outage: `PRICE_FAILURE=true docker compose up --build`.

---

## Price source

| Mode | How to run | Notes |
| --- | --- | --- |
| Demo (Compose and `make demo`) | default | ₹15,000 per gram |
| Live | `PRICE_SOURCE=live docker compose up --build` | GoldPrice.dev, 24K INR per gram |

Plain `uvicorn` or `make run` follows `config/settings.yaml`, which is `live`.

Live prices are indicative spot-derived references, delayed 15 minutes on the free plan, and
exclude GST and dealer premiums. Keyless access is limited to 10 requests a minute and 100 an
hour; every purchase asks for a fresh price, so set `GOLD_PRICE_API_KEY` for heavier use. A
price whose market timestamp is too old is refused. `python scripts/price_smoke.py` checks the
connection with one read-only call.

## Model providers (optional)

The model only labels unclear messages and words educational answers. It never chooses an
amount or records a purchase.

```bash
cp .env.example .env      # add a key
docker compose up --build
docker compose exec api python scripts/check_model.py
```

| `LLM_PROVIDER` | Key | Default model (`config/providers.yaml`) |
| --- | --- | --- |
| `gemini` (default) | `GEMINI_API_KEY` | `gemini-3.5-flash-lite` |
| `openrouter` | `OPENROUTER_API_KEY` | `nvidia/nemotron-3.5-super-vl:free` |
| `meta` | `META_API_KEY` | `muse-ember-1.1` |
| `none` | — | rules only |

`LLM_FALLBACKS` lists more providers to try. Each call gets 4 s and the chain 8 s. Override a
model with `GEMINI_MODEL`, `OPENROUTER_MODEL` or `META_MODEL`.

> When a key is set, chat text is sent to that provider. Do not type private information.

## Settings

Precedence: environment (then `.env`), `config/*.yaml`, built-in default. A bad value stops
startup.

| Name | Default | Meaning |
| --- | --- | --- |
| `PRICE_SOURCE` | `live` (`static` in Compose) | `live`, `static` or `http` |
| `PRICE_FAILURE` | `false` | Simulate a price outage |
| `PRICE_MAX_AGE_SECONDS` | `300` | Oldest acceptable price |
| `QUOTE_TTL_SECONDS` | `300` | How long a quote can be confirmed |
| `MIN_ORDER_INR` / `MAX_ORDER_INR` | `10.00` / `200000.00` | Order limits, GST included |
| `SIP_POLL_SECONDS` | `60` | Scheduler interval; `0` for manual runs |
| `ALLOW_TIME_TRAVEL` | `true` | Allow `run-due` for future dates (demo) |
| `ITR_AY`, `ITR_BELATED_DEADLINE` | `2026-27`, `2026-12-31` | Review against official guidance |
| `DATABASE_PATH`, `LOG_PATH` | `data/kuber.db`, `logs/app.jsonl` | Compose uses named volumes |

`docker compose down` keeps your data; `docker compose down -v` deletes it.

---

## Architecture

```text
 browser ─┐
          ├─▶ FastAPI ─▶ router ─▶ quotes / sips ─▶ SQLite (unique keys, append-only ledger)
 curl ────┘      │          │            │
                 │          │            └─▶ price service ─▶ demo | GoldPrice.dev | http
                 │          └─▶ optional model (labels and wording only)
                 └─▶ JSON log, one trace_id per request
```

| File | Job |
| --- | --- |
| `money.py` | Exact rupee, gram and GST arithmetic |
| `price.py`, `live_price.py` | Price sources and cache |
| `quotes.py`, `ledger.py` | Quote, confirm, record |
| `sips.py`, `schedule.py`, `scheduler.py` | Recurring purchases |
| `router.py`, `parser.py`, `replies.py`, `llm.py` | Chat |
| `safety.py`, `education.py`, `planning.py` | Sensitive messages, explanations, savings goals |
| `history.py`, `locking.py`, `db.py`, `schema.sql` | Storage and ordering |
| `obs.py` | Structured logs |

## Extras

- **Planning:** "save ₹1000 in 3 months" gives ₹333.34, ₹333.33, ₹333.33. It cannot buy anything.
- **Reconciliation:** `python scripts/reconcile.py scripts/anomalies.jsonl` reports a duplicate,
  a double charge and a missing confirmation, and exits 1.
- **Browser check and recording:** install `requirements-walkthrough.txt` and
  `python -m playwright install chromium`, then `make browser-check` or `make walkthrough`
  (recording needs FFmpeg).

The ₹10 minimum, GST and five-minute review follow the public
[digital gold page](https://www.simplifymoney.in/digital-gold.html). Digital gold is not
regulated by SEBI
([notice](https://www.sebi.gov.in/media-and-notifications/press-releases/nov-2025/caution-to-public-regarding-dealing-in-digital-gold-_97676.html)).
