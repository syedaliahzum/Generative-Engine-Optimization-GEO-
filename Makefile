# MetricAI Makefile for development and production

.PHONY: help build up down restart logs clean test migrate setup dev prod

help: ## Show this help message
	@echo "MetricAI Development & Production Commands"
	@echo "==========================================="
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

# Development Commands
dev: ## Start development environment
	docker-compose -f docker-compose.yml up -d postgres redis
	pip install -r requirements.txt
	alembic upgrade head
	uvicorn api.main:app --reload --host 0.0.0.0 --port 8000

worker-dev: ## Start Celery worker in development
	celery -A workers.celery_config worker --loglevel=info

beat-dev: ## Start Celery beat in development
	celery -A workers.celery_config beat --loglevel=info

flower-dev: ## Start Flower monitor in development
	celery -A workers.celery_config flower

# Docker Commands
build: ## Build all Docker images
	docker-compose build

up: ## Start all services
	docker-compose up -d

down: ## Stop all services
	docker-compose down

restart: ## Restart all services
	docker-compose restart

logs: ## View logs for all services
	docker-compose logs -f

logs-api: ## View API logs
	docker-compose logs -f api

logs-worker: ## View worker logs
	docker-compose logs -f worker

# Database Commands
migrate: ## Run database migrations
	docker-compose exec api alembic upgrade head

migrate-create: ## Create new migration
	docker-compose exec api alembic revision --autogenerate -m "$(MSG)"

db-shell: ## Access PostgreSQL shell
	docker-compose exec postgres psql -U metricai -d metricai

# Testing Commands
test: ## Run all tests
	pytest tests/ -v --cov=api --cov=workers --cov-report=term-missing

test-unit: ## Run unit tests
	pytest tests/unit -v

test-integration: ## Run integration tests
	pytest tests/integration -v

test-coverage: ## Generate test coverage report
	pytest tests/ --cov=api --cov=workers --cov-report=html
	@echo "Coverage report generated in htmlcov/index.html"

# Production Commands
prod: ## Deploy to production
	docker-compose -f docker-compose.yml up -d

prod-build: ## Build production images
	docker build -t metricai-api:latest --target api .
	docker build -t metricai-worker:latest --target worker .
	docker build -t metricai-beat:latest --target beat .

prod-push: ## Push images to registry
	docker tag metricai-api:latest $(REGISTRY)/metricai-api:latest
	docker tag metricai-worker:latest $(REGISTRY)/metricai-worker:latest
	docker push $(REGISTRY)/metricai-api:latest
	docker push $(REGISTRY)/metricai-worker:latest

# Monitoring Commands
monitor: ## Open monitoring dashboards
	@echo "Opening monitoring dashboards..."
	@echo "Grafana: http://localhost:3000 (admin/admin)"
	@echo "Prometheus: http://localhost:9090"
	@echo "Flower: http://localhost:5555"

# Maintenance Commands
clean: ## Clean up containers, volumes, and cache
	docker-compose down -v
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	rm -rf .pytest_cache
	rm -rf htmlcov
	rm -rf .coverage

backup: ## Backup database
	@mkdir -p backups
	docker-compose exec postgres pg_dump -U metricai metricai | gzip > backups/metricai_$(shell date +%Y%m%d_%H%M%S).sql.gz
	@echo "Database backed up to backups/"

restore: ## Restore database from backup
	@test -n "$(FILE)" || (echo "Usage: make restore FILE=backup_file.sql.gz" && exit 1)
	gunzip -c $(FILE) | docker-compose exec -T postgres psql -U metricai metricai
	@echo "Database restored from $(FILE)"

# Setup Commands
setup: ## Initial project setup
	cp .env.example .env
	@echo "Please edit .env file with your configuration"
	mkdir -p logs data ssl grafana/dashboards grafana/datasources
	@echo "Setup complete. Run 'make dev' to start development"

ssl-cert: ## Generate self-signed SSL certificate for development
	mkdir -p ssl
	openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
		-keyout ssl/key.pem -out ssl/cert.pem \
		-subj "/C=US/ST=State/L=City/O=MetricAI/CN=localhost"
	@echo "SSL certificates generated in ssl/"

# Health Check Commands
health: ## Check health of all services
	@echo "Checking service health..."
	@curl -f http://localhost:8000/health || echo "API: DOWN"
	@docker-compose exec -T redis redis-cli ping || echo "Redis: DOWN"
	@docker-compose exec -T postgres pg_isready || echo "PostgreSQL: DOWN"
	@echo "Health check complete"

# Utility Commands
shell-api: ## Access API container shell
	docker-compose exec api /bin/bash

shell-worker: ## Access worker container shell
	docker-compose exec worker /bin/bash

redis-cli: ## Access Redis CLI
	docker-compose exec redis redis-cli

format: ## Format code with black and isort
	black api/ workers/ tests/
	isort api/ workers/ tests/

lint: ## Run code linting
	flake8 api/ workers/ tests/
	mypy api/ workers/

security: ## Run security checks
	bandit -r api/ workers/
	safety check

# Performance Commands
scale-workers: ## Scale Celery workers
	docker-compose up -d --scale worker=$(COUNT)

benchmark: ## Run performance benchmarks
	locust -f tests/load/locustfile.py --host=http://localhost:8000

# Kubernetes Commands
k8s-deploy: ## Deploy to Kubernetes
	kubectl apply -k k8s/base/

k8s-delete: ## Delete from Kubernetes
	kubectl delete -k k8s/base/

k8s-status: ## Check Kubernetes deployment status
	kubectl get all -n metricai

k8s-logs-api: ## View Kubernetes API logs
	kubectl logs -f deployment/api -n metricai

k8s-logs-worker: ## View Kubernetes worker logs
	kubectl logs -f deployment/worker-tracking -n metricai

k8s-shell-api: ## Open shell in Kubernetes API pod
	kubectl exec -it deployment/api -n metricai -- /bin/bash

k8s-restart-api: ## Restart Kubernetes API deployment
	kubectl rollout restart deployment/api -n metricai

k8s-port-forward: ## Port forward Kubernetes services
	kubectl port-forward svc/api-service 8000:8000 -n metricai

# Database Seed Commands
seed-data: ## Seed database with sample data
	python scripts/seed_data.py

create-admin: ## Create admin user
	python scripts/create_admin.py

# Pre-commit Commands
precommit-install: ## Install pre-commit hooks
	pre-commit install

precommit-run: ## Run pre-commit hooks on all files
	pre-commit run --all-files