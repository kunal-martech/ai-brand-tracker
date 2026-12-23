# ai-brand-tracker

Tracks how an AI model talks about your brand, and whether that changes over time.

You list the questions your buyers ask ("best gift hamper brands in Mumbai"), your brand and your
competitors. The tool asks an AI model each question several times, records which brands are named,
in what order, with what tone, and whether the answer points to your website. Every run is saved, and
the next run is compared with the last one.

Python 3.9+. No dependencies, except the optional `anthropic` package, which is loaded only in real mode.

## Read this first: what it does and does not measure

An answer from the API is **not** what consumer ChatGPT, Claude.ai, Perplexity or Google AI Overviews
show people. Those products add web search, personalisation and location. This tool measures the
model's own knowledge and tendencies, which is a **proxy**. Use it to watch direction over time, not as
your "ranking in ChatGPT".

**Real mode has not been run by the author.** There was no API key in the build environment. Real mode
is tested only against a fake client (see Tests). The numbers in `samples/` come from `--mock`, a fake
model, and say nothing about any real assistant.

## Quick start (no API key needed)

```
python3 -m ai_brand_tracker run --config examples/config.example.json --mock
python3 -m ai_brand_tracker run --config examples/config.example.json --mock --mock-seed 2
python3 -m ai_brand_tracker diff
```

The second run produces the comparison. Reports go to `reports/`, runs to `history/`
(both are git-ignored). Open the `.html` report in a browser, or see
[samples/sample-report](samples/sample-report) for an actual two-run mock result.

Use your own brands: copy `examples/config.example.json` and edit it.

```json
{
  "brand": {"name": "Hamper & Co", "aliases": ["HamperCo"], "domain": "hamperco.example"},
  "competitors": [{"name": "GiftNest", "aliases": [], "domain": "giftnest.example"}],
  "questions": ["best gift hamper brands in Mumbai"],
  "runs_per_question": 5,
  "model": "claude-sonnet-5-5"
}
```

`runs_per_question` defaults to 3 (maximum 50). `model` defaults to `claude-sonnet-5-5`.

## Real mode

```
pip install anthropic
export ANTHROPIC_API_KEY=...        # or sign in with the Anthropic CLI
python3 -m ai_brand_tracker run --config my-config.json
```

Before any call, the tool prints the number of calls and an estimated cost ceiling, then asks `y/N`
(`--yes` skips the question). The ceiling assumes every call uses the 2000-token output limit and uses
a built-in price snapshot; check current prices yourself. Calls that are cut off at the token limit or
return nothing are recorded as errored samples and left out of the numbers. API keys are removed from
every error message.

## How to read the report

| Number | Meaning |
| --- | --- |
| Mention rate | Share of answers that name your brand. The "95% interval" is the range the true rate plausibly sits in (Wilson interval). Few answers means a wide range. |
| Average first position | Among answers that name you, where you appear: 1 means first brand named. Position counts only the brands you track. |
| Share of voice | Answers naming you, divided by all brand-answer pairs among tracked brands. |
| Citation rate | Share of answers containing your domain, in the text or as a URL. |
| Sentiment (rough) | A small word list read in the 80 characters around each mention. It misses sarcasm and context. Treat it as a hint. |

**Change versus previous run.** The tool calls a change in mention rate **real** only when the two
95% intervals do not overlap. Otherwise it says **within noise**. This is deliberately cautious: a
big-looking jump with few answers is usually noise. In the sample, the mention rate fell from 73.3% to
33.3% yet is "within noise" because the intervals (48.0% to 89.1% and 15.2% to 58.3%) overlap. More
runs per question narrow the intervals.

## Commands

- `run --config FILE [--mock] [--mock-seed N] [--yes] [--history-dir DIR] [--reports-dir DIR]`
- `diff [--history-dir DIR]` compares the last two runs.
- `report [--history-dir DIR] [--reports-dir DIR]` rebuilds Markdown, CSV and HTML from saved runs.

Reports: Markdown (model text escaped), CSV (spreadsheet formulas neutralised), and a single HTML file
with a strict content security policy, no scripts from outside and no external requests.
Everything from a mock run is labelled MOCK.

## Limitations

- Proxy, not the consumer products (above).
- Answers vary between calls; the intervals show how much.
- Name matching is exact on word boundaries (case-insensitive) for names and aliases you list. A brand
  that the model misspells is missed. A domain written inside a URL also matches an alias that equals
  the domain's first label.
- Sentiment is rough. Share of voice counts each brand once per answer.
- Questions are sent as a plain message with no system prompt, so answers reflect default behaviour.
- The price table is a snapshot and may be out of date.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | OK (also when you answer N at the cost prompt) |
| 2 | Bad input: config problem, bad arguments, fewer than 2 runs for `diff`, no history, SDK missing |
| 3 | All calls failed, or authentication failed. Nothing is saved |

## Tests

```
python3 -m unittest discover -s tests -t .
```

96 tests, offline, all passing on Python 3.14.2 (about 0.05 s) and on the system Python 3.9.6
(about 0.06 s), measured 2026-12-23. Real mode is covered with a fake client only.

## License

MIT, see [LICENSE](LICENSE). Product background: [docs/product-notes.md](docs/product-notes.md).
