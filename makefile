PYTHON := python3
VENV := .venv
PY := $(VENV)/bin/python
UVICORN := $(VENV)/bin/uvicorn
COMPOSE := docker compose -f infra/docker/docker-compose.yml

.PHONY: install services migrate start-api start-worker test clean

$(VENV)/bin/activate:
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -e ".[dev]"

install: $(VENV)/bin/activate

services:
	$(COMPOSE) up -d postgres redis

migrate: install
	$(PY) -m alembic upgrade head

start-api: install
	$(UVICORN) boombuble.api.main:app --reload --host 0.0.0.0 --port 8000

start-worker: install
	$(VENV)/bin/arq boombuble.worker.WorkerSettings

test: install
	$(PY) -m pytest -q

clean:
	rm -rf $(VENV)
