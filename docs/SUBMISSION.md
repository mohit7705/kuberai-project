# Submission checklist

- Share the source repository with its real history. Review the changes, decisions and AI attribution personally.
- Open the walkthrough link from a signed-out browser. The maximum duration is five minutes. The optional local recording command captures a software demonstration with real UI actions and test output. Review it before sharing. It does not include a spoken personal explanation.
- Include the real Task 1 teardown, with screenshots of each step, exact in-app language, friction, three changes and the timestamp from the real ₹10 receipt.
- Include the Task 0 one-pager with actual feedback from three referred friends, screenshots and criticisms. Complete the profile and social follows personally.
- Attach your current CV. Keep personal receipts, referral identities and CV outside a public source repository.
- Send within the original 48-hour window to talent.acquisition@simplifymoney.in with the subject `Simplify Money | Software Engg Intern - AI | Mohit Rao`.

## Task 2 verification

- Review the working tree and include the new education module and regression tests. Keep the database, logs and keys local. Run `python -m pytest -q`, `make verify-local` and `python scripts/check_model.py`. Keep the provider result private.
- On a Docker host run `docker compose config --quiet`, `docker compose up --build --wait`, `docker compose ps`, `curl -fsS http://127.0.0.1:8000/health`, `make test` and `make verify`. Inspect logs privately and run `docker compose down` without removing volumes.
- After committing the reviewed changes, run `make submission` for a clean source ZIP from HEAD. Push the intended branch and match the passing Actions run to `git rev-parse HEAD`.
- Run `make browser-check` and `make walkthrough` with ffprobe installed. Watch the entire recording at normal size. Check boot, question, purchase, SIP creation, three instalments, the same user's trace and passing tests. Check for secrets and verify the duration is at most 300 seconds.
- Upload the reviewed recording to unlisted YouTube or Loom. Verify playback signed out, then save the verified URL in `submission/walkthrough-link.txt` for the submission email.
