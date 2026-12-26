# Unfinished

## Not verified

- Docker: not yet run with the official `python:3.12-slim` image, because the build machine
  could not reach Docker Hub. Compose was run with a local stand-in image of that name.
- Gemini, OpenRouter and Meta: never called with a real key.
- Browser checks were run by hand-written Playwright scripts that are not in the repo.

## Not built

- Authentication: `user_id` is trusted as sent.
- Real payment: confirm is simulated. A gateway needs a pending state and verified callbacks.
- Scheduler: run-due is called by hand or by an external cron.
- History is not paginated, and the chat conversation is not kept after a reload.
- The log file is not rotated, and `trace_user.py` reads all of it.

## Known limits

- A model call that passes its deadline is abandoned, not cancelled.
- Devanagari gets only a few keywords without the model, and Hinglish replies.
- The chat lock is per process. With several workers the database still prevents a double
  charge, but two copies of one `message_id` could run side by side.
- `/docs` loads its scripts from a CDN. The app's own pages do not.
