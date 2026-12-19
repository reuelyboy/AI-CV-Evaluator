# AI CV Evaluator (team DBC) - run every target from the repo root.
#
#   make install   one-time setup: private .venv + all packages + .env template
#   make test      the full test suite (no network, no API key, no models)
#   make run       start the web interface on http://localhost:8080
#   make help      everything else
#
# Needs GNU make and Python 3.10+. On Debian/Ubuntu: sudo apt install python3-venv
# Already have the packages installed globally? Skip the venv: make test PY=python

VENV := .venv
ifeq ($(OS),Windows_NT)
    SYS_PYTHON ?= python
    PY ?= "$(VENV)/Scripts/python.exe"
else
    SYS_PYTHON ?= python3
    PY ?= $(VENV)/bin/python
endif

# Overridable on the command line:  make score CV=path/to/cv.pdf JOB=path/to/job.pdf
CV  ?=
JOB ?=
JOB_ARG := $(if $(JOB),--job "$(JOB)",)

.DEFAULT_GOAL := help
.PHONY: need-cv help install env models test coverage run score annotate rewrite demo ingest results clean

help:
	@echo "Setup"
	@echo "  make install         create .venv, install requirements.txt, create .env from the template"
	@echo "  make models          pull the local council model (needs Ollama: https://ollama.com)"
	@echo "Test"
	@echo "  make test            run all tests - needs no network, no API key and no models"
	@echo "  make coverage        the same, with a line-coverage table"
	@echo "Run (needs Ollama running, the model pulled, and GROQ_API_KEY in .env)"
	@echo "  make run             web interface on http://localhost:8080 (opens your browser)"
	@echo "  make score           council verdict for one CV        [CV=path] [JOB=path]"
	@echo "  make annotate        red-pen PDF for a scored CV -> out/annotated/   [CV=path]"
	@echo "  make rewrite         council-driven rewrite of one CV  [CV=path] [JOB=path]"
	@echo "  make demo            score then annotate one CV         CV=path"
	@echo "Data"
	@echo "  make ingest          every PDF in data/ -> out/features.csv (no models needed)"
	@echo "  make results         every saved verdict -> out/results.csv"
	@echo "  make clean           remove test and coverage leftovers (never touches out/)"

install:
	$(SYS_PYTHON) -m venv $(VENV)
	$(PY) -m pip install --quiet --upgrade pip
	$(PY) -m pip install --quiet -r requirements.txt
	$(MAKE) env
	@echo "Installed. Next: add your free Groq key to .env, then: make models, make test, make run"

env:
	$(SYS_PYTHON) -c "import pathlib, shutil; p = pathlib.Path('.env'); p.exists() or shutil.copy('.env.example', p)"

models:
	ollama pull llama3.1:8b

test:
	$(PY) -m pytest -q

coverage:
	$(PY) -m pytest -q --cov=cvpipe --cov=web --cov-report=term-missing

run:
	@echo "Starting the web interface - stop it with Ctrl+C"
	$(PY) web/webLink.py

score: need-cv
	$(PY) -m scripts.score_council "$(CV)" $(JOB_ARG)

annotate: need-cv
	$(PY) -m scripts.annotate_cv "$(CV)" $(JOB_ARG)

rewrite: need-cv
	$(PY) -m scripts.rewrite_one "$(CV)" $(JOB_ARG)

demo: score annotate

ingest:
	$(PY) -m scripts.ingest_all

results:
	$(PY) -m scripts.collect_results

need-cv:
	@$(if $(strip $(CV)),true,echo "Pass a CV, e.g. make score CV=path/to/cv.pdf" && false)

clean:
	$(SYS_PYTHON) -c "import pathlib, shutil; [shutil.rmtree(p, ignore_errors=True) for p in ('.pytest_cache', 'htmlcov')]; pathlib.Path('.coverage').unlink(missing_ok=True)"
