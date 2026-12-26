# Boundaries and remaining work

- Payments and custody are simulated. A real integration needs seller-issued quotes, settlement and refund rules for fractional remainders, verified payment callbacks and a provider transaction ID that survives retries.
- This is a local demo. Anyone with the same user ID can see the same records. The demo run button affects every user. Bind to localhost, use synthetic data and add authentication, ownership checks and operator-only controls before any shared deployment.
- The included polling loop works while the API runs. It does not charge missed historical dates. A multi-host deployment would use a durable scheduler and a server database. File locks coordinate local Unix workers. Use one worker on platforms without file locks.
- Speech recognition depends on browser and microphone support. Transcription can use a browser vendor's service. The user reviews the draft. Hinglish and selected Devanagari forms are covered, with incomplete support for other dialects and phrasing.
- Provider transports and fallback use test doubles. No live model key was supplied. A timed-out call can finish in a bounded background thread. Replace it with cancellable I/O before sustained provider traffic. The optional HTTP price source was tested with simulated responses.
- Transaction and chat pages are available. The dashboard still retrieves the full ledger and SIP history for its joined view. Large accounts would need a paged instalment endpoint and indexed aggregates.
- Rotated logs stay on disk. Define retention, access and deletion policies before real use. Boot repairs missing committed purchase and chat records. A failure before a turn is stored can still leave an incomplete conversation.
- The local Python and Chromium paths were exercised. The build environment had no Docker daemon. The supplied CI workflow exercises the official image and Compose on a Docker-enabled runner. Check its result before claiming a Docker pass.
