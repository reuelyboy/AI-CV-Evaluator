# AI CV Evaluator

[![Tests](https://github.com/reuelyboy/AI-CV-Evaluator/actions/workflows/tests.yml/badge.svg)](https://github.com/reuelyboy/AI-CV-Evaluator/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

A web application that scores CVs with a "council" of five AI judges instead of a single model. Each judge has its own persona and weighting, scores the CV against a seven-criterion rubric, and must back every criticism with a direct quote from the CV. The app then highlights those weaknesses on the original PDF and can rewrite a weak CV based on the council's feedback.

Built by a team of three as our final-year capstone project (CSC3003S) at the University of Cape Town, 2026.

![AI CV Evaluator web interface](docs/web-interface.png)

## Features

- **Council scoring:** five judges on different models (two local through Ollama, three hosted through Groq). Their scores are combined with the median, and a confidence label (high, medium or low) shows how much they agreed.
- **Evidence-backed feedback:** every criticism must quote the CV word for word. Quotes that don't appear in the CV are rejected before the score counts.
- **Red-pen annotations:** weaknesses are highlighted on the original PDF, coloured by severity, with the judges' notes on hover.
- **CV rewriting:** weak CVs can be rewritten section by section using the council's feedback.
- **Job matching:** score a CV against a specific job listing as well as on its own.
- **Batch ranking:** upload many CVs at once and see them ranked on a leaderboard.
- **Prompt-injection defence:** hidden text (white-on-white, tiny or off-page) is detected, removed before any model sees it, and boxed in magenta on the annotated PDF.
- **Reproducible results:** results are cached by document, rubric and model version, models run at temperature 0, and run-to-run variance was measured.

### Why a council?

In testing, one judge dropped a CV's score from 7.88 to 3.38 because the name on it was "Linus Torvalds". The council's median score didn't move, and its confidence label dropped from high to low, which flags the CV for a human to check rather than silently getting it wrong.

## How it works

```
 PDF upload ──► extract ──► normalise ──► segment ──► hidden-text check
                                                            │
                                                            ▼
              ┌──────────── council of five judges ────────────┐
              │  rubric  ·  personas  ·  quotes checked vs CV   │
              └───────────────────────┬────────────────────────┘
                                      ▼
                  median score + confidence + feedback
                     │                │                │
                     ▼                ▼                ▼
               web interface   annotated PDF     rewritten CV
```

| Path | What it holds |
|---|---|
| `cvpipe/` | Ingestion pipeline: PDF extraction, normalisation, segmentation, features, schema |
| `cvpipe/council/` | Rubric, model providers (Ollama, Groq), judges, aggregation and caching |
| `cvpipe/council/members/` | One YAML file per judge, with personas in `personas/` |
| `cvpipe/annotate.py` | The red pen that marks up the original PDF |
| `cvpipe/rewriter.py` | Section-by-section rewriter driven by the council's verdict |
| `web/` | Drag-and-drop web interface and local Python server |
| `scripts/` | Command-line entry points for scoring, annotating, rewriting and experiments |
| `tests/`, `web/testWeb.py` | 82 automated tests that need no network, API key or models |

## Getting started

Requires Python 3.10+, [Ollama](https://ollama.com) and a free [Groq API key](https://console.groq.com/keys).

```bash
git clone https://github.com/reuelyboy/AI-CV-Evaluator.git
cd AI-CV-Evaluator
make install      # creates .venv, installs packages and creates .env
                  # then add your Groq key to .env
make models       # pulls the local model through Ollama
make test         # runs the test suite
make run          # starts the web interface on http://localhost:8080
```

Without `make`:

```bash
pip install -r requirements.txt
cp .env.example .env              # add your Groq key
ollama pull llama3.1:8b
python -m pytest -q
python web/webLink.py
```

Score, annotate or rewrite a single CV from the command line:

```bash
make score CV=path/to/cv.pdf
make score CV=path/to/cv.pdf JOB=path/to/job.pdf
make annotate CV=path/to/cv.pdf
make rewrite CV=path/to/cv.pdf
```

On Debian or Ubuntu, exporting rewritten CVs to PDF also needs `libpango-1.0-0` and `libpangoft2-1.0-0`.

## Testing

```bash
make test         # or: python -m pytest -q
make coverage     # with a line-coverage report
```

Provider and council tests run against fake HTTP responses and fake models, so the suite needs no API key, network or local model.

## Known limitations

- No OCR: scanned pages and fonts without a text map are flagged, not read.
- Images such as logos are not evaluated.
- Non-English CVs are flagged as low confidence, because the local models can't read them reliably.
- Groq's free tier allows about 8,000 tokens per minute per model, which is why long CVs are rewritten one section at a time.

## Data and privacy

The CVs and job listings used during the project were supplied by the client for the course and are not included in this repository. Use your own PDFs to try it out. The evaluator stores only a document hash and scores, never CV text. Uploaded CVs, rewritten CVs and API keys are all gitignored.

## My role

I led the team and built the web application layer:

- The drag-and-drop interface (HTML, CSS, JavaScript) and the local Python server
- File storage and the database handler for uploaded CVs and scores
- Routing that connects evaluation, rewriting and ranking to the interface
- Batch upload with a ranked leaderboard, evaluation against job listings, result caching, input validation and user-facing warnings
- Automated tests for the web layer

## Team

- Reuel Polayya
- James Hofmeyr
- Kyle Dias Lobo

## Use of generative AI

Claude (Anthropic) was used as a coding assistant during development: it suggested code and tests that the team reviewed, ran and adapted. The council itself runs on open-weight models through Ollama and Groq.
