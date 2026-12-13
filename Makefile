.PHONY: up build migrate catalog load weather test status
up:
	docker compose up -d --wait db
build:
	docker compose build app
migrate:
	docker compose run --rm app python -m src.ingest migrate
catalog:
	docker compose run --rm app python -m src.ingest catalog
load:
	docker compose run --rm app python -m src.ingest latest
weather:
	docker compose run --rm app python -m src.weather load
test:
	docker compose run --rm app python -m pytest -q
status:
	docker compose run --rm app python -m src.ingest status
