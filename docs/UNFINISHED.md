# Unfinished

- Scheduler: run-due is called by hand or by an external cron.
- docker compose up: not yet run; the build machine could not reach Docker Hub.
- Gemini, OpenRouter and Meta: never called with a real key. Requests and parsing are tested
  with fake transports.
- A model call that passes its deadline is abandoned, not cancelled.
- The log file is not rotated, and trace_user.py reads all of it.
- Chat languages: Devanagari gets only a few keywords without the model, and Hinglish replies.
- Chat lock is per process. With several workers the database still prevents a double charge,
  but two copies of one message_id could run side by side.
- Real payment: confirm is simulated. A gateway would need a pending state and verified callbacks.
- Authentication: user_id is trusted as sent.
- Web app: browser checks were run by hand-written Playwright scripts that are not in the repo.
- Web app: history is not paginated.
- Web app: the conversation is not kept after a reload.
