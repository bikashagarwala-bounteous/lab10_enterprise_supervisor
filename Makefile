.PHONY: build up down reset logs test load shell-redis cache-flush

build:
	docker compose build

up:
	docker compose up -d

down:
	docker compose down

reset:
	docker compose down -v

logs:
	docker compose logs -f

logs-api:
	docker compose logs -f supervisor-api

logs-ui:
	docker compose logs -f streamlit

load:
	locust -f tests/load_test.py --headless -u 20 -r 2 --run-time 3m --host http://localhost:8000

load-ui:
	locust -f tests/load_test.py --host http://localhost:8000

shell-redis:
	docker exec -it redis redis-cli

cache-flush:
	docker exec redis redis-cli FLUSHDB

health:
	curl -s http://localhost:8000/health | python -m json.tool
