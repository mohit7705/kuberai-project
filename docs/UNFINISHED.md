# Open items

## Not finished

- **Phrasing coverage without a model.** Intent comes from written rules. Messages such as "can gold lose value?", "1.5 gram ka daam?", "600 ka sona dilado", "need gold for 350 rs", "got 20000 spare, ideas?" or "har din 20 ka sona jama karo" get a "didn't understand" reply. Nothing is charged. Next step: keep a held-out set of messages, measure with and without a model, and improve the classifier path before adding more patterns.
- **The classifier cannot label every intent.** It has no label for general gold information, so those rely on the rules.
- **Live price.** The adapter is tested with simulated responses. Behaviour when the gold market is closed is not confirmed: if the provider's timestamp stops advancing, purchases are refused as stale. Check this on a weekend, and add a clear "market closed" reply.
- **Docker.** Run `make test` and `make verify` on a machine with a Docker daemon before claiming a container pass.
- **Model providers.** Tested with stand-in responses. Run `scripts/check_model.py` with a real key.

## Boundaries

- Payments and custody are simulated. A real integration needs seller-issued quotes, settlement and refund rules for fractional remainders, verified payment callbacks and a provider transaction ID that survives retries.
- This is a local demo. Anyone with the same user ID sees the same records, and the demo run button affects every user. Add authentication, ownership checks and operator-only controls before any shared deployment.
- The polling loop works while the API runs and never charges missed dates. A multi-host deployment would use a durable scheduler and a server database. File locks coordinate local Unix workers; use one worker elsewhere.
- Speech input depends on the browser and may use its vendor's service. Hinglish and selected Devanagari forms are covered; other dialects are not.
- A timed-out model call can finish in a bounded background thread. Use cancellable I/O before sustained traffic.
- The dashboard loads the full ledger and SIP history. Large accounts need a paged instalment endpoint.
- Rotated logs stay on disk and contain chat text. Define retention, access and deletion before real use.
