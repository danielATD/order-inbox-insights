# order-inbox-insights

[![CI](https://github.com/danielATD/order-inbox-insights/actions/workflows/ci.yml/badge.svg)](https://github.com/danielATD/order-inbox-insights/actions/workflows/ci.yml)

A small bakery in Panama City sells in three places and hears from customers in two more. Online orders come from
Shopify. WhatsApp, phone and walk-in orders are typed by staff into a Google Sheet. Questions from the web form and
Instagram land in Airtable. Each source has its own format, and nobody can answer simple questions across all of them.

This project pulls the three sources through their APIs, normalizes them into one shape, labels every customer
question with an LLM (Claude), loads everything into SQLite and answers the owner's questions on one static page.
An exported n8n workflow runs it every morning and emails the owner the leads nobody answered.

The bakery and its data are made up (`scripts/make_fixtures.py`, seed 7), but the mess in the data is the kind I see
with my clients in Panama: phones typed six ways, `B/. 12.50` next to `12,50`, dates typed day first, the same order
typed twice, a date that does not exist.

![The dashboard built from the fixtures](docs/dashboard.png)

## Business question, data flow, answer

| Business question | Data flow | Answer (fixtures, November 2026) |
| --- | --- | --- |
| Which channel brings in the most paid revenue? | Shopify orders + Sheet rows, cancelled and unpaid out, grouped by channel | Online store: $1,921.00 of $2,891.75 (66%) in 41 orders |
| How much money is still pending, and where? | Orders with `paid = 0`, by channel | $326.00 unpaid, most from WhatsApp ($145.00) |
| Which products earn the most? | Shopify line items + Sheet rows, paid only | Whole chocolate cake: $1,088.00 from 34 units |
| What do customers ask about, and how fast do we answer? | Airtable records, labeled by category, reply time in hours | Custom orders are the top topic (9); 11 questions never got a reply |
| Which leads got no reply and never ordered after asking? | Inquiries labeled `is_lead`, no reply, no order from the same customer afterwards | 3 people to call first |
| Which customers buy through more than one channel? | One customer id across sources, matched by phone or email | 14 customers |

Every number above is checked in `tests/test_pipeline.py` against a sum computed straight from the raw fixture files.

## How the data flows

```
Shopify Admin API  (orders.json, Link header pagination)  ─┐
Google Sheet       (published as CSV)                      ├─> normalize ─> label with Claude ─> SQLite ─> SQL questions ─> dashboard.html
Airtable API       (records, offset pagination)           ─┘      │              │                                          answers.json
                                                                  │              └─ answer must be valid JSON with a known category,
                                                                  │                 otherwise the keyword rules are used and counted
                                                                  └─ quality report: rows in, rows dropped with the reason, duplicates merged
```

- `insights/sources.py` reads each source, offline from `fixtures/` or live from the APIs.
- `insights/normalize.py` turns every format into one: phones to `+507XXXXXXXX`, amounts to numbers (the balboa is 1:1
  with the dollar), dates to Panama time (UTC-5, no daylight saving), channel spellings to one name. A row that cannot
  be trusted is dropped and written down with its reason, never guessed.
- `insights/classify.py` labels each question as `custom_order`, `pricing`, `delivery`, `complaint`, `hours_location`
  or `other`, and says if it is a sales lead. It calls the Anthropic Messages API over HTTPS. The answer is validated
  before it is used. Without a key it uses keyword rules in Spanish.
- `insights/store.py` gives each person one customer id across all sources (union-find over phone and email: a Shopify
  order that has both ties a WhatsApp order to a web form question).
- `insights/questions.py` holds the questions as plain SQL.
- `insights/dashboard.py` writes one HTML file with no JavaScript, so it can be emailed or opened offline.
- `n8n/daily-follow-up.json` is an n8n workflow: schedule, run the pipeline, pick the unanswered leads, email the owner.

## Run it

No dependencies beyond Python 3.11+.

```
python -m insights               # offline: fixtures and keyword rules, no keys
python -m unittest -v            # 34 tests
open out/dashboard.html
```

Live mode reads its settings from `.env` (copy `.env.example`). Keys are only sent as request headers and never written
to disk or printed.

```
python -m insights --live            # read Shopify, the Sheet and Airtable
python -m insights --live --claude   # and label questions with Claude
```

## What is tested and what is not

Tested in CI on every push, with no API keys:
- every normalization rule, including the rows that must be rejected;
- that every input row ends up in the database, in the drop list or in the duplicate list;
- the dashboard numbers against sums computed from the raw files;
- the Claude backend with a fake HTTP layer: request shape, key only in the header, and fallback when the model
  invents a category, answers with something that is not JSON, or the network fails;
- Shopify and Airtable pagination with canned pages;
- the n8n workflow wiring, and its Code node run with Node against the real `answers.json`.

Not done yet, said plainly:
- I have not run live mode against a real Shopify store or Airtable base. The readers follow the public API docs and
  are tested with canned responses.
- I have not run the Claude backend with a real key for this project, so there is no accuracy number for the labels
  against the rules. That would be the next step: label a sample by hand and compare.
- I have not imported the workflow into a running n8n instance.

I used Claude Code while writing this. I read every part, and the tests run against the real fixture files.
