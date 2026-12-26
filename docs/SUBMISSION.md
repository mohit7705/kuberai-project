# Submission

## Send to

- To: talent.acquisition@simplifymoney.in
- Subject: `Simplify Money | Software Engg Intern - AI | Mohit Rao`

## Checklist

- [ ] Public repository with its real commit history. Do not squash it or create new history
      to look like work over time.
- [ ] No secrets in any commit: `git log -p --all | grep -nE "AIza[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9_-]{16,}"`
      prints nothing, and `git log --all --name-only --pretty=format: | grep -xE "\.env|.*\.db|.*\.jsonl"`
      prints nothing. Read the Meta key, if you have one, against the history by hand too.
- [ ] `README.md` renders on the repository page.
- [ ] Decision log: `docs/DECISIONS_DRAFT.md`, rewritten in your own words.
- [ ] AI disclosure: `docs/AI_DISCLOSURE.md`, with any other AI tools you used added.
- [ ] Unfinished list: `docs/UNFINISHED.md`, updated after your own Docker and key tests.
- [ ] Walkthrough recording, up to 5 minutes, link opens without signing in.
- [ ] Teardown.
- [ ] Task 0 one-pager.
- [ ] Updated CV.

## Walkthrough outline (5 minutes)

| Time | Show |
| --- | --- |
| 0:00 | `docker compose up`, open `/`, say payment is simulated |
| 0:40 | Chat: a question, then "1000 ka gold le lo", then confirm |
| 1:50 | Buy panel: breakup, countdown, double click, one row in History |
| 2:40 | SIP on day 31, run a due date, pause |
| 3:30 | `scripts/trace_user.py` beside History |
| 4:10 | One AI mistake, one decision you are unsure about |

## Email text

Hello,

Please find my submission for the Software Engineering Intern (AI) assignment. It includes
the repository, a walkthrough of up to five minutes, the README, decision log, AI
disclosure, unfinished list, teardown, Task 0 one-pager and my updated CV.

Payment in the project is simulated.

Thank you,
Mohit Rao
