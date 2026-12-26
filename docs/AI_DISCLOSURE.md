# AI disclosure

AI tools wrote much of this project's code, tests and documents. Earlier project notes also
report Claude (Anthropic) use; this packaging step was implemented with GitHub Copilot in
VS Code. More cases are in [AI_LOG.md](AI_LOG.md).

## One real mistake: "half a lakh" (AI_LOG.md entry 1)

Message: `buy gold for half a lakh` (that is, ₹50,000).

**Wrong version.** The parser handled "a lakh" and ignored the word before it, so the
message read as ₹1,00,000, twice what was asked, with nothing marked as doubtful.

**Fixed version.** In `app/parser.py`, `_words_to_digits` marks the amount unclear when it
sees such a word, so chat asks for the figure and creates no quote:

```python
        if word in (
            "saadhe",
            "sade",
            "sadhe",
            "paune",
            "sava",
            "half",
            "quarter",
            "aadha",
            "aadhe",
            "couple",
            "few",
        ):
            unclear = True
```

Output of `parse("buy gold for half a lakh", ...)`:

| Version | amounts | unclear |
| --- | --- | --- |
| Without the guard | `100000` | `False` |
| Current | `100000` | `True` |

The original wrong file was not kept. The "without the guard" row was reproduced by
removing the `"half"` line from a copy of the current parser and running it.

The amount is still read as 100000 inside the parser; the flag is what stops the quote.
`tests/test_chat.py::test_wording_that_must_not_become_a_quote` covers this message.
