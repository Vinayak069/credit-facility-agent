# credit-facility-agent

An agent that reads a credit agreement, pulls out the facility terms with a
verbatim citation for each one, and then computes the borrowing base and
covenant tests from a loan tape. A reviewer checks the terms in a web UI, edits
any of them, and recomputes.

The split is deliberate: **the language model only turns legal text into typed,
cited fields. Every number in the report is computed by plain, tested Python.**

![Run view](docs/screenshot.png)

## Why

A warehouse or forward-flow lender to a consumer-lending fintech advances cash
against a pool of loans. Every month someone has to:

1. read the credit agreement for the eligibility criteria, advance rate,
   concentration limits and covenants,
2. run the servicer's loan tape against them, loan by loan,
3. work out the borrowing base, the availability and whether any covenant is
   breached, and
4. show their working to the lender.

Steps 2-4 are mechanical but error-prone in spreadsheets. Step 1 is reading,
which is where a model helps, and also where a wrong number costs money. This
project automates all four while keeping a human in charge of step 1.

## What it does

```
credit agreement (.txt) ──► extractor ──► 13 terms, each with § + verbatim quote
                              │              │
                  rules  or  LLM agent       ▼
                                      citation check  ──► reviewer edits in UI
                                             │
loan tape (.csv) ──► tape validation ──► engine ──► eligibility per loan (all reasons)
                                                   excess concentrations
                                                   borrowing base waterfall + availability
                                                   covenant tests
```

* **Two model backends for the agent.** The Anthropic Messages API, or any
  tool-calling open model served locally by Ollama (`cfa/llm_ollama.py`
  translates the message format both ways, so the agent loop is identical).
* **Two extractors.** A rule baseline (regex + number parsing, free, offline)
  and a tool-using LLM agent. Both go through the same citation check, so they
  are scored the same way.
* **Agent tools.** `list_sections`, `read_section`, `search_agreement`,
  `record_term`, `finish`. The model only sees the agreement through these.
  `record_term` type-checks the value and verifies the quote; a rejected call
  goes back to the model as a tool error so it can fix it. The loop is written
  by hand (no framework) so every call is validated and logged in a trace the
  UI shows.
* **Citation check** (`cfa/grounding.py`). A term is accepted only if its quote
  appears word for word in the agreement and the value can be read off the
  quote, whether written as `85%`, `eighty-five percent (85%)`, `$150,000,000`
  or `Two Hundred Fifty Million Dollars`. Quotes that state more than one
  candidate number are flagged for review.
* **Tape validation** (`cfa/tape.py`). Missing columns stop the run. Bad rows
  (unknown state, outstanding above original, future dates, duplicate ids,
  out-of-range FICO, missing APR) are kept and marked ineligible with a
  `DATA_QUALITY` reason, never silently dropped.
* **Engine** (`cfa/engine.py`). Lists every reason a loan fails, not just the
  first; removes obligor then state excess concentrations; caps at the
  facility limit; reports availability or deficiency; tests a delinquency
  ratio and a weighted-average FICO covenant. Eligible + ineligible always
  adds back to the pool.
* **Web UI** (React + TypeScript + Vite). KPI tiles, waterfall, covenant
  cards, editable terms with clickable citations that highlight the clause in
  the agreement, the agent trace, and a filterable loan table with CSV export.
* **API** (FastAPI + SQLite). Create a run from samples or uploads, fetch it,
  post reviewer overrides to recompute without re-extracting, download
  loan-level results.

## Results

All data is synthetic (`cfa/synth.py`, fixed seeds): 30 agreements in three
drafting styles and a 3,000-loan tape with six planted data defects.

| Style | What makes it hard |
|---|---|
| plain | digits only (`85%`, `$150,000,000`) |
| formal | words with digits in brackets (`sixty (60) days`) |
| hard | numbers in words only, full state names, a trigger-event step-down rate written before the base rate, a "fewer than five days" carve-out inside the delinquency definition |

Rule baseline (`python evals/run_evals.py --extractor rules`):

| Metric | Value |
|---|---|
| Field accuracy (390 fields) | 92.3% |
| Documents with every field right | 20/30 (plain 10/10, formal 10/10, hard 0/10) |
| Wrong values that still passed the citation check | 30 |
| ...of those flagged for review by the multiple-numbers check | 20 |
| Correct values flagged needlessly | 0 |
| Borrowing base error vs gold terms (mean / max over 30 docs) | 4.8% / 16.7% |

The baseline is perfect on the easy styles and fails every hard document: it
takes the trigger-event advance rate and reads the 5-day carve-out as the
delinquency threshold. A wrong advance rate moved the borrowing base by up to
16.7%. Those wrong values are still correctly *cited*, which is the point of
the eval: a citation check catches invented numbers, not misread clauses.

The agent is scored with the same script, on a hosted model or a free local one:

```bash
# hosted (Anthropic API)
export ANTHROPIC_API_KEY=...
python evals/run_evals.py --extractor agent --limit 6   # quick check; prints tokens and estimated cost

# local, free (Ollama)
ollama pull qwen3:8b
python evals/run_evals.py --extractor agent --backend ollama --model qwen3:8b --limit 6
```

Results are written to `evals/results/`, one file per backend.

## Run it

```bash
pip install -e ".[dev]"
pytest -q                                   # 67 tests, no network needed
python evals/run_evals.py --extractor rules

cd web && npm ci && npm run build && cd ..
uvicorn cfa.api:app --port 8000             # open http://localhost:8000
```

For UI development run `npm run dev` in `web/` (it proxies `/api` to port 8000).
To enable the agent extractor in the UI, start the server with either
`ANTHROPIC_API_KEY` set (`CFA_MODEL` overrides the model) or
`CFA_BACKEND=ollama` with Ollama running (`CFA_OLLAMA_MODEL` overrides the
default `qwen3:8b`).

Regenerate the synthetic data with `python data/make_data.py`.

## Conventions the engine uses

Agreements differ on these, so they are stated rather than hidden:

* Concentration limits are measured against the eligible pool balance before
  any concentration deduction. Obligor excess is removed first; state excess is
  measured on balances net of obligor excess (pro rata), so nothing is
  deducted twice.
* Delinquency ratio = balance at or past the covenant DPD threshold / balance
  of loans not charged off or paid off. Rows that fail validation are left out
  of both sides.
* Weighted-average FICO is weighted by outstanding principal over eligible
  loans.

## Tests

`tests/` covers the number parser (digits, words, fractions), the citation
check, tape validation, the engine against a seven-loan tape worked out by hand
(`tests/test_engine.py` has the arithmetic in its docstring), the rule
baseline, the API, and the agent loop against a scripted fake model: a
rejected quote that is then corrected, parallel tool calls answered in one
message, bad section ids, refusals and the turn limit. The Ollama adapter is
tested end to end against a fake local server.

## Limits

* Agreements are plain text. Real ones are PDFs with tables and amendments;
  PDF parsing and amendment tracking are not done.
* 13 terms. Real facilities also have excess spread and portfolio yield
  triggers, roll rates, vintage tests and dilution reserves.
* Synthetic documents follow templates, so the eval says more about
  robustness to known traps than about real-world accuracy.
* The citation check proves a value is in the quote, not that it is the right
  clause. The multiple-numbers flag narrows that gap but does not close it,
  which is why the reviewer step exists.

## Layout

```
cfa/agreement.py      section parsing and keyword search
cfa/numbers.py        numbers in digits and words
cfa/grounding.py      citation check and state-name matching
cfa/extract_rules.py  rule baseline
cfa/agent.py          tool definitions, the agent loop, backend selection
cfa/llm_ollama.py     local-model backend (Ollama)
cfa/tape.py           loan tape parsing and validation
cfa/engine.py         eligibility, concentrations, borrowing base, covenants
cfa/pipeline.py       extraction + review overrides + engine
cfa/api.py, store.py  FastAPI app and SQLite run store
cfa/synth.py          synthetic agreements and tapes
evals/run_evals.py    extraction and borrowing-base error metrics
web/                  React UI
```
