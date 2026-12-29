# DeckLens AI

DeckLens reads a public startup pitch deck and returns seven evidence-linked fields, four rubric scores, and a review of unsupported or inconsistent claims. The two included analyses were generated with GPT-6 Luna through the OpenAI Responses API. Open the dashboard without credentials to inspect the saved results, compare decks, and download JSON.

[Approach](#approach) · [Tools](#tools) · [Prompts](#actual-prompts) · [What failed](#what-failed)

![Sample analysis with slide references](assets/sample.png)

## Run locally

Tested on Windows with Python 3.11.9. From the repository directory, run these PowerShell commands. Activation is optional.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m streamlit run app.py
```

For fresh analysis, copy `.env.example` to `.env` if the local file is absent. Set `OPENAI_API_KEY` there. Environment variables take precedence. The sample dashboard needs neither a key nor the PDF files. A PDF enables page previews. Upload mode requires consent to submit the public deck to OpenAI.

The model is fixed to `gpt-6-luna`. Manual dashboard and CLI runs log usage in `.runtime/manual_usage.sqlite` without a project spending cap. Fresh requests incur API charges. For Codex live testing only, set `DECKLENS_CODEX_TEST=1` in the process environment before launching Python. This uses the original `.runtime/usage.sqlite` ledger with ceilings of 40 calls and 200,000 accounted tokens. Lower either using `MAX_API_CALLS` or `MAX_TOTAL_TOKENS`. The default input limits are 20 MB and 50 pages. Set `MAX_PDF_MB` and `MAX_PAGES` to lower those limits. Streamlit also caps browser uploads at 20 MB.

Tesseract with English language data is optional. Install the Tesseract executable through your OS package manager or a Windows installer, then confirm `tesseract --version`. Set `TESSERACT_CMD` to its executable if it is outside PATH. The application also checks the usual Windows installation directory. Missing OCR or a timeout sends affected pages to selective vision during fresh analysis.

## Sample inputs and outputs

Place legally obtained copies under `data/sample_decks/` using the exact names in the manifest. The generator checks each file hash before submitting it. PDF redistribution permission was not established. The public repository contains source references, derived JSON and dashboard screenshots. [Filenames, SHA-256 hashes, sources and page counts](data/sources.json)

| Deck | Provenance | Output |
|---|---|---|
| Airbnb, 14 pages | Public Upmetrics reproduction of an early deck. [PDF source](https://upmetrics.co/templates/airbnbs-pitch-deck.pdf) | [Airbnb JSON](outputs/airbnb_analysis.json) |
| UberCab, 25 pages | User-supplied local PDF. The original download URL is unknown. [Public slides](https://www.slideshare.net/slideshow/uber-pitch-deck/79089661) · [Founder’s publication](https://medium.com/@gc/the-beginning-of-uber-7fb17e544851) | [UberCab JSON](outputs/uber_analysis.json) |

```powershell
.\.venv\Scripts\python -m scripts.analyze_samples
.\.venv\Scripts\python -m scripts.evaluate
.\.venv\Scripts\python -m pytest -q
```

Use `--force` on the generator for deliberate re-analysis. Each successful sample is saved atomically. Forced reruns consume API credits.

## Approach

```mermaid
flowchart LR
    PDF --> Validation --> Native[Native text and layout]
    Native --> OCR[Local OCR as needed]
    OCR --> Vision[Selected page images]
    Vision --> Extraction[Structured extraction]
    Extraction --> Check[Python citation checks]
    Check --> Review[Semantic and numerical review]
    Review --> Scores[Rubric scoring]
    Scores --> JSON[Validated JSON]
    JSON --> Dashboard[Viewer and local comparison]
```

PyMuPDF preserves one-based PDF page order, dimensions, text blocks and approximate image coverage. Pillow prepares bounded-resolution grayscale images for pytesseract. Confidence, warnings and visual observations persist in private intermediate files. The PDF page label is retained if present. A printed number drawn into a scanned image may differ from the PDF page number. All exported citations use PDF pages.

Short decks fit in full-document context. Reviewing every page lets the model compare a forecast on one slide with reported progress elsewhere. There are no embeddings, retrieval index, vector database or external fact-checking calls. Mixed pages receive OCR even when native text is available. Low-confidence, image-heavy market and financial content can receive a separate vision pass in batches of four pages.

The normal text pipeline makes three structured Responses calls. Pydantic constrains the model responses. Each fact has typed evidence with a PDF page, evidence type and excerpt. Missing fields use null, an empty source array and `not_found`. Multiple facts can be stored per section. Fields can also be partial or uncertain. Raw model proposals are checked before review. The verifier can correct them against the original evidence. Python checks the review again before publication. Exact matching normalizes Unicode, whitespace and case. A matching visual observation establishes a link to the interpretation recorded for that page. It does not authenticate the wording as a direct slide quotation. [Stage schemas](src/schema.py) · [Final JSON validation](src/result.py)

Claim review covers source attribution, assumptions, forecasts, competing definitions and conflicting figures. Python can check explicit sums, products, ratios and growth when cited operands, units and periods are comparable. The arithmetic check allows 0.5% relative tolerance or 5% for approximate inputs. Semantic interpretation still requires review. A company statement establishes what the company reported. Independent substantiation requires supporting evidence. [Arithmetic checks](src/arithmetic.py)

### Rubric

| Category | Criteria in scoring order | Maxima |
|---|---|---|
| Team | Experience, technical and business capability, complementary responsibilities, achievements | 3, 3, 2, 2 |
| Market | Opportunity, target customers, methodology, sources | 3, 2, 3, 2 |
| Traction | Adoption, commercial validation, growth, evidence | 3, 3, 2, 2 |
| Clarity | Problem, solution, business model, presentation, funding objectives | 2, 2, 2, 2, 2 |

Zero corresponds to missing evidence, one to a vague assertion, two to specific evidence, and three to substantiation where the criterion allows three points. Python checks each maximum and computes the four totals and their equal-weight average. Missing evidence describes the deck’s disclosure. The comparison uses existing results locally.

## Tools

| Tool | Role |
|---|---|
| Python 3.11 and PyMuPDF | Read PDF pages, extract text and render slide previews. |
| Pillow, pytesseract and Tesseract | Prepare images and recover text from scanned slides. |
| OpenAI Python SDK, Responses API and GPT-6 Luna | Interpret visuals, extract facts, review claims and score decks. |
| Pydantic | Validate structured responses and exported JSON. |
| Streamlit, Pandas and Plotly | Display evidence, compare scores and export results. |
| SQLite and SHA-256 | Track API usage and identify cached analyses. |
| python-dotenv and pytest | Load local configuration and run automated tests. |

### Actual prompts

The files below are loaded directly as developer instructions for their respective calls. Each output records the prompt hashes. Document text and selected images are submitted as user-role data.

| Stage | Instruction excerpt |
|---|---|
| [Visual](prompts/visual_analysis.txt) | “Mark unreadable content explicitly.” |
| [Extraction](prompts/extraction.txt) | “Separate plans, forecasts, market validation and achieved traction.” |
| [Verification](prompts/verification.txt) | “Repair citation errors from the supplied Python findings.” |
| [Scoring](prompts/scoring.txt) | “Cite exact integer keys from evidence_catalog in evidence_ids.” |

### Persistence and budget

The final cache includes the PDF hash, model, prompt hashes, rubric, schema, source code fingerprint, source metadata and extraction settings. Private stage checkpoints allow interrupted runs to resume. SQLite provides atomic budget reservations across processes. Each attempted request reserves estimated input, image allowance and maximum output before the network call. SDK retries are disabled. A failed attempt with unavailable usage retains the whole reservation. The ledger records reasoning tokens as a subset of output. The request estimator is conservative on these samples but is not a provider tokenizer. Uploaded documents, local intermediates and the ledger stay outside Git.

## Results and evaluation

| Deck | Team | Market | Traction | Clarity | Overall | Matched field excerpts |
|---|---:|---:|---:|---:|---:|---:|
| Airbnb | 8 | 7 | 3 | 10 | 7.00 | 15/16 |
| UberCab | 0 | 6 | 2 | 8 | 4.00 | 10/17 |

Airbnb’s output identifies the 10% commission, testimonials, $500K ask and 80,000-transaction target. UberCab’s output distinguishes the 15 recruited clients and five advisors from future operating scenarios, and preserves “a few million” as the funding objective. Both are assessments of evidence in the historical decks.

Both outputs pass final schema validation. All 14 requested sections have values, and all 14 include the corresponding reference page (100%). Manual comparison found the main reference fact represented in each of 14 sections. This limited check does not measure accuracy of every subordinate detail. The normalized excerpt check passed for 25/33 field citations (75.8%). All 52 scoring citations linked to catalog excerpts. The eight category scores stayed in bounds. The two examples contain no entirely absent section. The null path was tested with fixtures. [Reference facts](data/ground_truth/reference.json) · [Independent flag review](data/ground_truth/review.json)

The saved flags include manual corrections. Airbnb's 84M projected trips at $25 each yield $2.1B, so the arithmetic warning was removed. The 15% capture assumption lacks an adoption model. The $24 commission example leaves a small rounding question. UberCab?s seven city shares sum to 52.37% if PA means Philadelphia, broadly consistent with 50%. The 22% top-four revenue share lacks competitor data. The earlier run recorded in the experiment log had different flags. Exhaustive recall has not been measured. [Comparison JSON](outputs/comparison.json)

![Local comparison table and score chart](assets/comparison.png)

### What failed

Airbnb supplied no native text. OCR recovered prose but dropped the $500K figure on page 14. Vision recovered the ask. One sandbox connection failed, and one verification response ended mid-JSON. The verifier received a larger output allowance. A later scoring response paraphrased a citation and failed validation. Indexed excerpts eliminated free-form score citations. UberCab’s original scoring catalog exceeded the remaining reservation. Reusing verified excerpts allowed the request to complete within budget. Several extraction excerpts still combine noncontiguous text and fail strict matching. The saved outputs explicitly mark those excerpts unverified. [Experiment log](EXPERIMENT_LOG.md)

### Usage and timing

Initial sample generation recorded **17 attempted requests**, including 15 successful structured responses and two failed attempts. One successful scoring response was subsequently rejected by local citation checks. Reported usage was **96,944 input + 23,282 output = 120,226 tokens**, including 1,570 reasoning tokens. The two failed attempts retained 55,199 reserved tokens. Total budget consumption was **175,425/200,000**. Logged request time was **143.10 seconds** including failures. The current Airbnb and UberCab outputs record 22.00 and 52.50 seconds respectively. These runs can reuse checkpoints.

The estimated cost for metered successful responses is **US$0.02134**, using standard uncached rates of $0.10/M input tokens and $0.50/M output tokens checked on 29 December 2026. Actual billing, discounts and failed-request charges are unknown. [OpenAI model pricing](https://developers.openai.com/api/docs/models/gpt-6-luna)

### Tests and limitations

26 automated cases passed. They cover PDF and mixed-image extraction, missing OCR, timeouts, mocked OCR, empty sections, invalid schema, citation checks, rounding and incomparable periods, API failures, durable ceilings, cache invalidation, prompt/data separation, sample viewing without a key, upload consent, mocked upload analysis and JSON download. Live sample generation verifies account access. The upload UI uses that same core but was exercised with a mocked LLM pipeline. Prompt/data separation tests do not measure adversarial robustness.

OCR confidence can hide wrong digits. Several facts group related metrics together. The validator can reject semantically sound paraphrases and can accept an accurately copied excerpt that does not prove the conclusion. Comparison “fields with supported evidence” counts sections marked found or partial. The API ledger covers the entire development run, while per-result metrics cover requests made during the final invocation. Future work should prioritize labeled claim-level evaluation, individual table-cell provenance and stronger arithmetic adjudication before adding more dashboard features.

## Files

- `app.py` and `.streamlit/` contain the Streamlit UI and theme. Comparison uses Pandas and Plotly.
- `src/` contains PDF/OCR processing, Responses calls, the persistent ledger, Pydantic schemas, scoring, cache handling and comparison.
- `prompts/` contains the four executed prompt templates.
- `data/` contains provenance and evaluation references. Production extraction receives no ground-truth input.
- `outputs/` contains the two live sample analyses and their comparison.
- `scripts/`, `tests/` and `assets/` contain the CLI entry points, tests and actual dashboard screenshots.

