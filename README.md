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

Real mode was run three times on 25 Dec 2026 through the Claude Code CLI (one fictional-brand run and two running-shoes runs; see the last section). Otherwise it is tested only against a fake client (see Tests). The numbers in `samples/` come from `--mock`, a fake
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

Config rules: every name and alias must be unique across the brand and all competitors, ignoring case;
questions must be unique; the file may start with a UTF-8 byte-order mark. Each brand or competitor
accepts `"case_sensitive": true` to match its names exactly as written (default is case-insensitive).
Names that are common words (Apple, Delta, Box, Orange) are unreliable: the tool cannot tell the brand
from the word, so use a distinctive alias or `case_sensitive`, and read some answers yourself.

## Real mode

```
pip install anthropic
export ANTHROPIC_API_KEY=...        # or ANTHROPIC_AUTH_TOKEN
python3 -m ai_brand_tracker run --config my-config.json
```

Before any call, the tool checks that `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` is set (a profile
from `ant auth login` cannot be detected reliably; add `--skip-auth-check` if you use one) and that the
history and reports directories are writable. It then prints the number of calls and an estimated cost
ceiling, and asks `y/N` (`--yes` skips the question; with no input at all, for example in a pipe, it
exits 2). The ceiling assumes every call uses the 2000-token output limit and uses a built-in price
table (source and date are printed; model ids with a date suffix are matched without it). A model that is
not in the table gets "unknown price, no ceiling" instead of a guess. Calls that are cut off at the token
limit, refused, or return nothing are recorded as errored samples and left out of the numbers; the summary
counts truncated and refused answers separately. API keys are removed from every error message.

If a run ends early (Ctrl-C, or credentials rejected mid-run) the answers collected so far are saved and
flagged `incomplete`. If the history file cannot be written, the run is dumped to
`ai-brand-tracker-run-<time>.json` in the current directory and the path is printed.

**Low quality runs.** A run with fewer than 80% successful calls, or fewer than 10 usable answers, is
marked low quality, still saved and reported, and `run` exits 1. Any comparison involving it says
"insufficient data". The default example (15 answers) is above the threshold; 3 questions x 3 runs is not.

## How to read the report

| Number | Meaning |
| --- | --- |
| Mention rate | Share of answers that name your brand. The "95% interval" is the range the true rate plausibly sits in (Wilson interval). Few answers means a wide range. |
| Average first position | Among answers that name you, where you appear: 1 means first brand named. Position counts only the brands you track. |
| Share of voice | Answers naming you, divided by all brand-answer pairs among tracked brands. |
| Citation rate | Share of answers containing your domain, in the text or as a URL. |
| Sentiment (rough) | A small word list read in the 80 characters around each mention. It misses sarcasm and context. Treat it as a hint. |

**Change versus previous run.** The tool calls a change in mention rate **real** only when the two
95% intervals do not overlap. Otherwise it says **not distinguishable at this sample size**, which
does not mean nothing changed. Two caveats:

- Repeat answers to the same question are correlated, so the intervals are **optimistic** (too narrow).
- The non-overlap rule is **conservative** and can miss real changes. As extra information, the tool also
  prints a two-proportion z-test p-value; it assumes independent answers too, so it is optimistic as well.

In the sample, the mention rate fell from 73.3% to 33.3%. The verdict is "not distinguishable" because
the intervals (48.0% to 89.1% and 15.2% to 58.3%) overlap, while the z-test gives p = 0.028: the two
rules disagree, which is why the verdict should not be read as proof of "no change". More runs per
question narrow the intervals.

If the brand, the mode (mock or real) or the set of questions differs between two runs, the verdict is
**not comparable** (a different model is only noted). The HTML chart shows only runs for the same brand.

## Commands

- `run --config FILE [--mock] [--mock-seed N] [--yes] [--skip-auth-check] [--history-dir DIR] [--reports-dir DIR]`
- `diff [--history-dir DIR]` compares the last two runs (percentages to 1 decimal, and the rule is printed).
- `report [--history-dir DIR] [--reports-dir DIR]` rebuilds Markdown, CSV and HTML from saved runs.

Reports: Markdown (model text escaped), CSV (spreadsheet formulas neutralised), and a single HTML file
with a strict content security policy, no scripts from outside and no external requests.
Everything from a mock run is labelled MOCK.

## Limitations

- Proxy, not the consumer products (above).
- Answers vary between calls; the intervals show how much.
- Name matching works on word boundaries for names and aliases you list (case-insensitive unless
  `case_sensitive`). Text is NFKC-normalised, curly quotes become straight and whitespace is collapsed
  on both sides first. Words written without spaces (Chinese, Japanese, Thai and similar) are matched
  without the boundary check. When a match lies inside a longer match of another tracked name ("Delta" in
  "Delta Air Lines"), the shorter one is dropped. A brand that the model misspells is missed. A domain written inside a URL also matches an alias that equals
  the domain's first label.
- Sentiment is rough. Share of voice counts each brand once per answer.
- Questions are sent as a plain message with no system prompt, so answers reflect default behaviour.
- The price table is a snapshot (source and date are printed at the cost prompt) and may be out of date.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | OK (also when you answer N at the cost prompt) |
| 1 | Run saved but low quality (see above) |
| 2 | Bad input: config problem, bad arguments, unwritable history or reports directory, fewer than 2 runs for `diff`, no history, SDK missing, no input at the cost prompt |
| 3 | No successful answer, credentials missing or rejected, run stopped early (partial run saved if it has answers), or history could not be written (run dumped to a fallback file) |

## Tests

```
python3 -m unittest discover -s tests -t .
```

141 tests, offline, all passing on Python 3.14.2 (0.17 s) and on the system Python 3.9.6
(0.20 s), measured 2026-12-25. Real mode is covered with a fake client only.

## License

MIT, see [LICENSE](LICENSE). Product background: [docs/product-notes.md](docs/product-notes.md).

## Real-model run (25 Dec 2026)

Config `examples/config.example.json` (3 questions x 5 runs = 15 calls, `claude-sonnet-5-5`): 15 of 15 answers used, 0 errored, 0 truncated, 0 refused. Mention rate for the fictional brand "Hamper & Co": 0.0% (0 of 15, 95% interval 0.0% to 20.4%); GiftNest and BoxJoy also 0 mentions. The model named real brands instead. Files: `samples/real-run-2026-12-25/`.

How it was run: through the Claude Code CLI (`claude -p`, Sonnet, Claude Code's system prompt replaced, tools disabled), using a local stand-in for the `anthropic` package, not the Anthropic API directly. Effort, structured output and server-side settings were not applied. The CLI's organization settings injected a memory-file instruction in a first attempt, so the stand-in appends a note telling the model to ignore it; that attempt was discarded and the run repeated. This is one small run: it shows real behaviour, not a benchmark.

### Real brands: running shoes, Nike tracked (25 Dec 2026)

The fictional-brand run only showed that the pipeline works. This one uses a well-known public category: tracked brand Nike, competitors Adidas, Asics, Brooks, Hoka, New Balance. Five buyer questions x 5 samples = 25 calls per run, same model and method as above, and the identical config run twice. Files: `samples/real-run-2026-12-25-category/` (`config.json`, `history/`, `report/`, `diff.txt`). In both runs 25 of 25 answers were used, 0 errored, 0 truncated, 0 refused.

**This tool asks the model without web search.** The numbers measure the model's own knowledge of the category, not what a search-connected assistant shows. Brands the model names that are not on the tracked list (for example Saucony) are not counted, so share of voice is among the six tracked brands only.

Mention rate (answers naming the brand, n = 25, 95% Wilson interval), run 1 then run 2:

| Brand | Run 1 | Run 2 |
| --- | --- | --- |
| Nike | 32.0% (8/25, 17.2% to 51.6%) | 40.0% (10/25, 23.4% to 59.3%) |
| Adidas | 8.0% (2/25, 2.2% to 25.0%) | 20.0% (5/25, 8.9% to 39.1%) |
| Asics | 96.0% (24/25, 80.5% to 99.3%) | 88.0% (22/25, 70.0% to 95.8%) |
| Brooks | 96.0% (24/25, 80.5% to 99.3%) | 96.0% (24/25, 80.5% to 99.3%) |
| Hoka | 68.0% (17/25, 48.4% to 82.8%) | 68.0% (17/25, 48.4% to 82.8%) |
| New Balance | 76.0% (19/25, 56.6% to 88.5%) | 80.0% (20/25, 60.9% to 91.1%) |

Share of voice (brand's share of all tracked-brand mentions): Nike 8.5% then 10.2%; Adidas 2.1% then 5.1%; Asics 25.5% then 22.4%; Brooks 25.5% then 24.5%; Hoka 18.1% then 17.3%; New Balance 20.2% then 20.4%.

First-position rate (answers where the brand is the first tracked brand named; computed from the saved samples, not a built-in report column): Nike 0 of 25 (0.0%) then 1 of 25 (4.0%); Adidas 0 then 0; Asics 10 then 10 (40.0%); Brooks 11 then 11 (44.0%); Hoka 0 then 0; New Balance 4 (16.0%) then 3 (12.0%). Nike's average first position when mentioned was 3.62 then 3.60.

Nike by question (run 1 then run 2): beginners 60% then 60%; marathon training 100% then 80%; cushioned long distance 0% then 40%; wide feet 0% then 0%; half marathon 0% then 20%. Citation rate was 0.0% in both runs (the model gave no links).

Run 1 vs run 2 verdict, from `diff`: Nike mention rate 32.0% to 40.0% (+8.0 points), "not distinguishable at this sample size" (intervals overlap; z-test p = 0.556, informational). Share of voice 8.5% to 10.2%, citation rate unchanged. The same config produced a different Nike mention count on a repeat, so differences of this size between two runs are noise. What held across both runs: Brooks and Asics were named in almost every answer, Nike in about a third to two fifths, Adidas rarely. Each run's 25 answers cover only 5 questions and are correlated, so the intervals are optimistic.
