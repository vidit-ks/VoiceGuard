.PHONY: install lock migrate seed test eval load-test dev-backend dev-frontend run up down

install:
	python -m pip install -e ".[dev]"

lock:
	python -m pip freeze --exclude-editable > requirements.lock

migrate:
	alembic upgrade head

seed:
	python -m voiceguard.services.demo_loader

test:
	pytest tests -v

eval:
	python benchmarks/evaluation.py

load-test:
	python benchmarks/load_test.py

dev-backend:
	uvicorn voiceguard.main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	cd frontend && npm run dev

run:
	docker build -t voiceguard . && docker run --rm -p 8000:8000 voiceguard

up:
	docker compose up --build

down:
	docker compose down
