# Product notes

## The problem

Buyers increasingly ask an AI assistant "which brand should I buy?" instead of searching. A marketer
has no simple way to know whether their brand is named in those answers, how it is described, or whether
that shifted after a campaign or a model update. One-off checks by hand are anecdotes: the same question
can give different answers each time.

## The user

A marketer or founder at a small brand or agency who can edit a text file and run one command. They do not
need a platform; they need a repeatable check with an honest statement of how much to trust a change.

## What the tool does

Asks a model the same category questions repeatedly, records mentions, order, rough sentiment and domain
citations, stores each run, and compares the last two runs using non-overlapping 95% Wilson intervals so
noise is not reported as progress.

## Success metrics (proposed, not measured)

- A first-time user gets a report from `--mock` in under 5 minutes.
- A user can state, after reading a diff, whether a change is real or noise.
- No run stores or prints an API key.
- Repeat users run it on a regular schedule (for example monthly) and keep their history.

## Known gap

The API model is a proxy for consumer assistants, which add web search, personalisation and location.
Whether API-model tendencies track consumer-product answers is unvalidated.

## Out of scope

- Querying consumer ChatGPT, Claude.ai, Perplexity or AI Overviews, or scraping them.
- Web search, personalisation or location simulation.
- Multiple providers, scheduling, dashboards, hosting, accounts.
- Accurate sentiment analysis, or claims about causes of a change.
- Recommendations for changing content.
