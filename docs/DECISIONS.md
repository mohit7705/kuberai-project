# Decisions behind the gold demo

## 1. Where the model stops

The model can label an unclear sentence and phrase an educational answer. Python reads the price, amount and date. A free-form function call would have made the chat code shorter, but it would also have let a second model attempt change a number. The core journey runs with no model key, so a reviewer can reproduce it offline after installation. The trade-off is visible when slang needs a second question.

For an ambiguous amount like “half a lakh”, the parser asks for digits. A second model vote could sound more confident without making the amount any safer. We also check generated wording for promises and claims of completed orders. These checks can reject a useful answer, so there is a local fallback.

## 2. A question is cheap. A cancelled plan is expensive.

“Can you pause my SIP?” is a usable command. “Can you explain how to pause my SIP?” asks for help. Matching the word *pause* was enough to change the plan in both cases. The revised grammar requires a direct command. Cancellation now needs a second turn bound to the selected IDs. This adds friction to a deliberate cancellation, but cancelling is terminal. A direct pause is still reversible.

## 3. The five-minute price belongs to a specific quote

A single buy endpoint would save a call. It would also let a rate change between the message and the debit. The quote stores all displayed figures for 300 seconds. A correction invalidates the previous quote and shows a new one. The cost of honouring the old price is bounded by expiry. A production seller would have to guarantee the same window.

An approval carries the ID on the card. Without it, a delayed click on an old quote could confirm a replacement. When chat drops a quote and reports it as cancelled, the stored quote must also stop accepting confirmations.

## 4. What ₹10 actually buys

The input amount includes GST. At the demo rate ₹10.00 splits into ₹9.71 of gold value and ₹0.29 of GST. Dividing ₹9.71 by ₹15,000 and dropping digits after the fourth decimal gives 0.0006 g. Rounding to the nearest unit would over-credit some purchases. Rounding down leaves ₹0.71 of value unrepresented in the credited weight in this example. This demo records the full split and rounded grams. It does not refund that difference. Real settlement needs a provider-approved remainder policy, especially for many small orders.

## 5. Retry identity comes from the order

An idempotency key handles transport retries. It cannot catch a second click that gets a different key. The ledger also has a unique source per quote or per plan and scheduled date. Deduplicating by amount and time alone would prevent someone placing two genuine ₹500 orders. A new quote and a new confirmation are a new purchase.

## 6. Keep the requested day through February

Adding 30 days moves a monthly plan across calendar months. Taking February’s last day as the new anchor would permanently move a 31st plan to the 28th. The schedule stores the original anchor separately and clamps only the current occurrence. A weekly request starting yesterday gets a proposed start today in chat, with an explanation. The direct API rejects past starts because it cannot ask a follow-up.

## 7. No surprise catch-up debits

A missed Monday cannot be bought at Monday’s price on Wednesday. The scheduler retries missing prices on the due date. Later it marks unresolved price failures and missed dates separately. Backfilling would raise the count of successful instalments at the cost of unexpected debits. A small polling loop in the API avoids a broker and another container. The API must be running for this to work.

## 8. A rate outage has an expiry too

An emergency hardcoded rate on the HTTP path would make the app appear healthy while inventing a price. Instead, a five-minute last-good price can be used with a visible cached label. After that, requests for new prices fail. Existing quotes settle from stored terms. The cache is in memory, so a cold restart during an outage is deliberately conservative.

A live purchase does not use that five-minute allowance: it needs a fresh fetch. The one exception is a rate-limit reply, where a price fetched in the last 60 seconds is reused, because the free plan allows only 10 requests a minute. Docker Compose starts on the demo rate so that a reviewer's run does not depend on a third party. The cost is that live pricing is opt-in there.

## 9. SQLite and FastAPI for one local deployment

FastAPI validates the strict money strings and exposes the request schema. SQLite keeps plans, receipts, pending chat state and retries in one file. PostgreSQL would be the first alternative for multiple hosts. For this workload, short write transactions and unique constraints make it easy to test two racing confirmations against the same file. Price fetches stay outside write transactions.

Serving the static UI from FastAPI keeps the demo to one origin and one startup command. I kept verification on a separate temporary database because running all due plans on the main database would affect every user. CI checks the running container separately.

## 10. What can be reconstructed without SQLite

A list of transaction IDs cannot explain why the user bought gold. Structured logs therefore include the redacted message, response, decision, quoted terms and receipt. A separate trace command reads only logs, including rotated files. It counts a replay once. This creates a privacy cost. Use synthetic users and apply access control and retention before sharing a real deployment. Recovery can restore committed purchases and saved turns, but cannot recreate an event that was never persisted.
