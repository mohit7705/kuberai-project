# AI disclosure

Earlier project notes record Claude for implementation and GitHub Copilot in VS Code for packaging. OpenAI ChatGPT with Codex reviewed the supplied implementation, reproduced bugs, wrote changes and tests, generated documentation and automated a local browser walkthrough. The commit history includes AI-authored changes. The walkthrough uses simulated money.

Claude Code was used for a final verification pass: black-box probing of the chat and API, mutation checks on the arithmetic, fixes for phrasing gaps, a rounding test gap and the live-price rate limit, and documentation updates.

## A case where plausible code was wrong

The original fraction fix detected ambiguity but left a candidate number in the parser. The single-message test passed. The following two-turn example exposed a different route.

1. Send “I want to invest half a lakh”.
2. Choose “gold”.

The earlier branch in the router stored the parser’s only candidate, even if the parser had marked it unclear.

```python
amount = parsed.amounts[0] if len(parsed.amounts) == 1 else None
self._set_pending(user_id, "INVEST", {"amount": amount})
```

That produced a ₹1,00,000 quote for an expression meaning ₹50,000. The revised code separates a candidate from an amount safe to carry to the next turn.

```python
def _clean_amount(self, parsed: Parsed) -> str | None:
    if parsed.unclear or parsed.grams or len(parsed.amounts) != 1:
        return None
    return parsed.amounts[0]
```

“Gold” now selects an asset. It leaves the amount unresolved. “Monthly” after “start a SIP of half a lakh” leaves the same uncertainty. A subsequent “yes” cannot create a plan or a financial entry.

The previous and corrected blocks can be checked in the repository history. The regression is in `tests/test_journeys.py::test_unresolved_amount_never_returns`. The corrected implementation was also AI-assisted. Earlier single-turn examples are in [the AI log](AI_LOG.md).
