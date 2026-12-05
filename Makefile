.PHONY: up down logs test
up:
	docker compose up --build -d
down:
	docker compose down
logs:
	docker compose logs -f
test:
	curl --fail http://localhost:8080/health
	curl --fail http://localhost:8080/ready
