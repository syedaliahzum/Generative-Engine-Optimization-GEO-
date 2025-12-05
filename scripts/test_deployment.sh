#!/bin/bash
# MetricAI Local Deployment Test Script
# This script tests all components of the MetricAI stack

set -e  # Exit on error

# Colors for output
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Function to print colored output
print_success() {
    echo -e "${GREEN}✅ $1${NC}"
}

print_error() {
    echo -e "${RED}❌ $1${NC}"
}

print_info() {
    echo -e "${YELLOW}ℹ️  $1${NC}"
}

print_section() {
    echo ""
    echo "=================================================="
    echo "$1"
    echo "=================================================="
    echo ""
}

# Check if command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Wait for service to be ready
wait_for_service() {
    local url=$1
    local service_name=$2
    local max_attempts=30
    local attempt=1

    print_info "Waiting for $service_name to be ready..."

    while [ $attempt -le $max_attempts ]; do
        if curl -f -s "$url" > /dev/null 2>&1; then
            print_success "$service_name is ready!"
            return 0
        fi
        echo -n "."
        sleep 2
        attempt=$((attempt + 1))
    done

    print_error "$service_name failed to start after $max_attempts attempts"
    return 1
}

# Main script
print_section "MetricAI Local Deployment Test"

# Check prerequisites
print_section "1. Checking Prerequisites"

if command_exists docker; then
    print_success "Docker is installed: $(docker --version)"
else
    print_error "Docker is not installed. Please install Docker first."
    exit 1
fi

if command_exists docker-compose; then
    print_success "Docker Compose is installed: $(docker-compose --version)"
else
    print_error "Docker Compose is not installed. Please install Docker Compose first."
    exit 1
fi

if command_exists curl; then
    print_success "curl is installed"
else
    print_error "curl is not installed. Please install curl first."
    exit 1
fi

# Check if .env exists
if [ -f .env ]; then
    print_success ".env file exists"
else
    print_error ".env file not found. Please create it first."
    exit 1
fi

# Stop any existing containers
print_section "2. Cleaning Up Existing Containers"
docker-compose down -v 2>/dev/null || true
print_success "Cleaned up existing containers"

# Build and start services
print_section "3. Building and Starting Docker Services"
print_info "This may take a few minutes..."

docker-compose up -d --build

if [ $? -eq 0 ]; then
    print_success "All services started successfully"
else
    print_error "Failed to start services"
    exit 1
fi

# Wait for services to be ready
print_section "4. Waiting for Services to Be Ready"

# Check PostgreSQL
print_info "Checking PostgreSQL..."
for i in {1..30}; do
    if docker-compose exec -T postgres pg_isready -U metricai > /dev/null 2>&1; then
        print_success "PostgreSQL is ready"
        break
    fi
    echo -n "."
    sleep 2
done

# Check Redis
print_info "Checking Redis..."
for i in {1..30}; do
    if docker-compose exec -T redis redis-cli ping > /dev/null 2>&1; then
        print_success "Redis is ready"
        break
    fi
    echo -n "."
    sleep 2
done

# Wait for API
wait_for_service "http://localhost:8000/health" "API"

# Show running services
print_section "5. Running Services"
docker-compose ps

# Run database migrations
print_section "6. Running Database Migrations"
docker-compose exec -T api alembic upgrade head

if [ $? -eq 0 ]; then
    print_success "Database migrations completed successfully"
else
    print_error "Database migrations failed"
    exit 1
fi

# Test API health
print_section "7. Testing API Health"
HEALTH_RESPONSE=$(curl -s http://localhost:8000/health)
echo "Health Response: $HEALTH_RESPONSE"

if echo "$HEALTH_RESPONSE" | grep -q "healthy"; then
    print_success "API health check passed"
else
    print_error "API health check failed"
fi

# Test API documentation
print_section "8. Testing API Documentation"
DOCS_STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/docs)

if [ "$DOCS_STATUS" = "200" ]; then
    print_success "API documentation is accessible at http://localhost:8000/docs"
else
    print_error "API documentation is not accessible"
fi

# Show service URLs
print_section "9. Service URLs"
echo ""
echo "📊 API Documentation: http://localhost:8000/docs"
echo "🌺 Flower (Worker Monitoring): http://localhost:5555"
echo "📈 Grafana (Metrics): http://localhost:3000 (admin/admin123)"
echo "🔍 Prometheus (Metrics): http://localhost:9090"
echo ""

# Check logs for errors
print_section "10. Checking for Errors in Logs"
echo "Recent API logs:"
docker-compose logs --tail=20 api

print_section "Test Deployment Complete!"

echo ""
echo "Next steps:"
echo "1. Create an admin user: make create-admin"
echo "2. Seed sample data: make seed-data"
echo "3. Run the full test suite: ./scripts/test_api.sh"
echo ""
echo "To view logs: docker-compose logs -f [service_name]"
echo "To stop services: docker-compose down"
echo ""
