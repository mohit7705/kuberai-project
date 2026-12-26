# Decisions (draft)

1. Amounts with extra decimals, even zeros ("100.000"), are rejected.
2. Money input is a plain decimal string, an integer or a Decimal. No exponents, commas or spaces. The chat parser will normalise text first.
3. An unset or empty environment variable takes its default.
4. DATABASE_PATH (default data/kuber.db) is an extra setting.
5. Tables are STRICT with CHECK constraints, so fractional or inconsistent amounts cannot be stored.
6. An extra insert trigger stops INSERT OR REPLACE from rewriting the ledger.
7. anchor_day: daily 0, weekly 0 (Monday) to 6, monthly 1 to 31.
8. An instalment has a ledger transaction if and only if its status is SUCCESS.
9. Layout files belonging to later steps are created in those steps, not as empty stubs.
10. Added error code INVALID_REQUEST for missing or malformed request fields.
11. quote_requests stores what was asked (amount or grams), so 10 g and ₹154500 stay different requests.
12. A repeated request returns the open quote at its locked rate, even if the price has moved.
13. A quote is expired from the exact second of expires_at.
14. A replay returns the saved receipt with replay set to true.
15. The price cache lives in memory, so a restart clears it and an outage then refuses quotes.
16. The http source expects {"rate_inr_per_gram": "..."} before GST. The 2 second timeout applies to each network operation.
17. run-due refuses a past as_of, because it would backdate a charge.
18. start_date may be at most 366 days ahead and as_of at most 1830 days.
19. A SIP with the same user, amount, frequency and anchor is the same SIP, even if paused or given another start date.
20. A ledger row for an instalment is keyed by SIP and due date, a second guard against double charging.
21. Cancelling closes price-pending instalments as SKIPPED_PRICE.
22. The price is read once per run.
23. day_of_month with a daily or weekly SIP is refused.
24. In chat, any new request drops a waiting quote or proposal, so an old "yes" cannot charge. Greetings, unclear messages and refused attacks keep it.
25. A "no" marks the chat's quote CANCELLED.
26. A confirmation with a message_id records what it will confirm before acting, so a retry cannot confirm a newer quote.
27. A model label never pauses, resumes or cancels a SIP; the user is asked to say it.
28. "Can you buy ...?" with an amount is a request for a quote. "Should I", "maybe", "if", "my friend wants to" are not.
29. A one-time purchase with another date is refused, not quoted for now.
30. Fractions in words ("half a lakh"), foreign currencies and two different amounts are asked about, never guessed.
31. The model's answer is rejected if it has an unlisted number, claims an action, gives a verdict or, for advice, omits GST or SEBI.
32. LLM_PROVIDER=none turns off the fallbacks too.
33. A low-confidence label is final. Only failures and unusable replies go to the next provider.
34. A claim that payment was already made, with a request for gold, is refused.
35. Logs hold the chat text, so a journey can be rebuilt. Configured keys are redacted.
36. At startup, ledger rows missing from the log are written as purchase_recovered.
37. A log write failure is reported on stderr and never fails a purchase.
38. A card's yes or no carries the card's ID. A stale card changes nothing.
39. The web app is plain files served by FastAPI, under a same-origin content policy.
