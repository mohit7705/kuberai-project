# Decision log (draft)

A draft to rewrite in your own words. Check each "Rejected" and "Unsure about" against what
you actually think; they were worded by AI from the code and the earlier draft.

## 1. Exact money, strict input
- Decided: Decimal in code, integers in storage, plain decimal strings in the API. Extra
  decimals (even "100.000"), exponents and commas are refused. SQLite tables are STRICT with
  CHECK constraints.
- Rejected: floats; silently rounding what the user typed.
- Why: a charged amount must be exactly what was shown.
- Unsure about: refusing "100.000" may annoy a real client.

## 2. Quote, then confirm
- Decided: a quote locks the rate and expires at the exact second of `expires_at`. Confirm
  never reads the price. A repeated request returns the open quote even if the price moved.
- Rejected: buying at the live price in one call.
- Why: the customer agrees to specific figures.
- Unsure about: honouring a locked rate for 300 s during a fast market.

## 3. Two guards against double charging
- Decided: an idempotency key per request, plus one ledger row per quote, or per SIP and due
  date. A replay returns the saved receipt marked `replay: true`. An insert trigger stops
  `INSERT OR REPLACE` rewriting the ledger.
- Rejected: relying on the client's key alone.
- Why: clients lose keys and users double-click.
- Unsure about: keys are kept for ever.

## 4. The price is never invented
- Decided: use a recent last-good price during an outage, then refuse. Keep it in memory.
  The HTTP source has a 2 s timeout for each network operation.
- Rejected: a built-in fallback rate; saving the cache to disk.
- Why: a wrong rate is worse than no quote.
- Unsure about: a restart during an outage refuses quotes at once.

## 5. SIPs never backdate
- Decided: run-due refuses a past date, reads the price once per run, and marks missed dates
  skipped. The same user, amount, frequency and anchor is the same SIP. Cancelling closes
  price-pending instalments.
- Rejected: catching up on missed instalments.
- Why: a late charge at a different rate is one the customer did not expect.
- Unsure about: whether two identical SIPs should be allowed.

## 6. Any new request drops a waiting confirmation
- Decided: in chat, a new request clears the waiting quote or proposal; greetings, unclear
  messages and refused attacks keep it. "No" cancels the quote. Each card's yes or no
  carries its ID, and a message_id records what it confirms before acting.
- Rejected: letting "yes" apply to the most recent thing whenever it arrives.
- Why: an old "yes" must not charge for something else.
- Unsure about: users who ask one question before saying yes must request again.

## 7. Ask when unsure
- Decided: rules parse amounts and dates. "Half a lakh", foreign currency and two amounts
  are asked about. "Should I", "maybe" and "my friend wants" are not orders. A claimed
  payment with a request for gold is refused.
- Rejected: letting the model extract amounts.
- Why: money is decided only by backend code.
- Unsure about: rules miss phrasings, especially in Devanagari.

## 8. The model only labels and words
- Decided: its answer is rejected if it has an unlisted number, claims an action, gives a
  verdict or omits GST or SEBI for advice. A model label never changes a SIP. A
  low-confidence label is final; only failures try the next provider. `none` turns off
  fallbacks too.
- Rejected: free-form answers; asking providers until one is confident.
- Why: a model can be wrong or manipulated.
- Unsure about: the answer checks are patterns and can be both too strict and too loose.

## 9. A journey can be rebuilt from the log alone
- Decided: JSON lines with a trace_id, chat text included, keys redacted. Purchases missing
  after a crash are written at startup. A log failure never fails a purchase.
- Rejected: reading the database to trace; failing the purchase when logging fails.
- Why: the assignment asks for tracing from logs, and the ledger is the record of truth.
- Unsure about: storing chat text is a privacy cost and would need a retention rule.

## 10. Plain web app, and verification kept apart from data
- Decided: static files served by FastAPI under a same-origin content policy.
  `verify.sh` starts its own server on a temporary database.
- Rejected: a JavaScript framework; running the check against the live database.
- Why: one command to run, and run-due charges every user.
- Unsure about: `make verify` therefore does not exercise the running compose container;
  the compose health check only shows that it answers.
