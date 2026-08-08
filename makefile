PYTHON := python3
VENV := .venv
PY := $(VENV)/bin/python
UVICORN := $(VENV)/bin/uvicorn
COMPOSE := docker compose -f infra/docker/docker-compose.yml
HYPERFRAMES_ENV := .env.hyperframes
HYPERFRAMES_COMPOSE := docker compose --env-file .env --env-file $(HYPERFRAMES_ENV) -f infra/docker/docker-compose.yml

.PHONY: install services hyperframes-env hyperframes migrate start-api start-worker test clean

$(VENV)/bin/activate:
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -e ".[dev]"

install: $(VENV)/bin/activate

services:
	$(COMPOSE) up -d postgres redis

hyperframes-env:
	@if [ ! -f "$(HYPERFRAMES_ENV)" ]; then \
		umask 077; \
		token="$$(openssl rand -hex 32)"; \
		printf '%s\n' \
			'HYPERFRAMES_ENABLED=true' \
			'HYPERFRAMES_RENDERER_URL=http://127.0.0.1:18788' \
			"HYPERFRAMES_RENDER_TOKEN=$$token" \
			'HYPERFRAMES_TIMEOUT_SEC=1800' \
			'HYPERFRAMES_FALLBACK_TO_FFMPEG=true' \
			> "$(HYPERFRAMES_ENV)"; \
		echo "已生成 $(HYPERFRAMES_ENV)（权限仅当前用户可读写）"; \
	fi
	@token="$$(awk -F= '$$1 == "HYPERFRAMES_RENDER_TOKEN" { print substr($$0, index($$0, "=") + 1) }' "$(HYPERFRAMES_ENV)")"; \
		test "$${#token}" -ge 24 || (echo "$(HYPERFRAMES_ENV) 中的 HYPERFRAMES_RENDER_TOKEN 至少需要 24 位" && exit 1)

hyperframes: hyperframes-env
	$(HYPERFRAMES_COMPOSE) --profile hyperframes up -d --build hyperframes-renderer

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
