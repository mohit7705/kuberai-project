# AI log

Each entry: wrong version, fixed version, why.

## 1. Fractions in words (step 4, parser.py)
- Wrong: "buy gold for half a lakh" was read as 100000.
- Fixed: "half", "quarter", "aadha" and similar mark the amount unclear, so chat asks.
- Why: the AI-written parser handled "a lakh" and ignored the word before it.

## 2. Foreign currency (step 4, parser.py)
- Wrong: "buy gold worth $500" was read as 500 rupees.
- Fixed: currency signs and words other than rupees mark the amount unclear.
- Why: the symbol was skipped and only the digits were kept.

## 3. "chalu karo" (step 4, router.py)
- Wrong: "... 500 ka sona SIP chalu karo" (start a SIP) was treated as resume.
- Fixed: resume needs "again", "phir se", "resume" or a bare "meri SIP chalu karo".
- Why: the first pattern assumed "chalu" always meant restart.

## 4. "worth 500" read as a request for advice (router.py)
- Wrong: "buy gold worth 500 every month" gave a one-time quote.
- Fixed: "worth 500" and "500 worth of" no longer block a SIP proposal.
- Why: the SIP rule treated any "worth" as "is it worth it?". Found by
  tests/test_hidden_style.py.

## 5. "mat" after the verb (router.py)
- Wrong: "gold khareedo 500 ka mat" (don't buy) gave a quote.
- Fixed: a closing "mat" after a buy verb is a negation.
- Why: the pattern only looked for "mat" before the verb.

## 6. A repeated "yes" left no log line (logs, router.py)
- Wrong: replay was logged only inside quotes.confirm_quote, so a second chat "yes",
  which answers from the last receipt, logged no purchase_replayed.
- Fixed: that path logs purchase_replayed too.
- Why: the AI put the log call in one of the two replay paths. Found by tests/test_logs.py.

## 7. The Start button broke its own label (styles.css)
- Wrong: with `overflow-wrap: anywhere` on the page, "Start" wrapped as "Star" / "t".
- Fixed: buttons do not shrink or wrap their labels.
- Why: the AI set the wrapping rule for long chat text and buttons inherited it. All
  browser checks passed; it was seen in a screenshot.

## 8. "then confirm" with no Confirm button (step 3, buy.js)
- Wrong: every quote showed "Quote ready. Check the figures, then confirm.", even during a
  price outage, when the panel hides Confirm.
- Fixed: with the price unavailable, the line says Confirm is hidden.
- Why: the AI assumed no quote could arrive during an outage, but an open quote is reused.
  Found by a browser check.

## 9. A rounding change that no test noticed (tests)
- Wrong: the weight-purchase test used 10 g at ₹15,000, where rounding up and half up give
  the same total. Changing `rounding=ROUND_UP` to `ROUND_HALF_UP` on the GST step left all
  912 tests passing.
- Fixed: `tests/test_verification.py` uses 1 g at ₹15,000.01, which gives 15450.0103: up is
  ₹15450.02, half up is ₹15450.01.
- Why: the example had no third decimal, so it could not tell the two rules apart.

## Follow-up review

The first half-lakh fix only protected a direct buy. A later conversation test reproduced a ₹1,00,000 quote after the asset menu. The fix now drops ambiguous candidates before saving the conversation. The same test covers foreign currency and SIP follow-ups.

During the follow-up work, using a random suffix to order log archives produced an incorrect timeline when several rotations shared the same clock reading. A test with a fixed clock exposed this. Archives now have an ordered suffix within each timestamp.
