#!/bin/bash
# MetricAI API Integration Test Script
# Tests all API endpoints and AI integrations

set -e

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

# Configuration
API_URL="http://localhost:8000"
TEST_EMAIL="test-$(date +%s)@example.com"
TEST_PASSWORD="TestPassword123!"

# Counters
TESTS_PASSED=0
TESTS_FAILED=0

# Functions
print_success() {
    echo -e "${GREEN}✅ $1${NC}"
    TESTS_PASSED=$((TESTS_PASSED + 1))
}

print_error() {
    echo -e "${RED}❌ $1${NC}"
    TESTS_FAILED=$((TESTS_FAILED + 1))
}

print_info() {
    echo -e "${YELLOW}ℹ️  $1${NC}"
}

print_section() {
    echo ""
    echo -e "${BLUE}=================================================="
    echo "$1"
    echo -e "==================================================${NC}"
    echo ""
}

test_endpoint() {
    local method=$1
    local endpoint=$2
    local data=$3
    local expected_status=$4
    local description=$5
    local auth_header=$6

    print_info "Testing: $description"

    if [ -n "$auth_header" ]; then
        response=$(curl -s -w "\n%{http_code}" -X "$method" \
            "$API_URL$endpoint" \
            -H "Content-Type: application/json" \
            -H "Authorization: Bearer $auth_header" \
            -d "$data" 2>/dev/null)
    else
        response=$(curl -s -w "\n%{http_code}" -X "$method" \
            "$API_URL$endpoint" \
            -H "Content-Type: application/json" \
            -d "$data" 2>/dev/null)
    fi

    status_code=$(echo "$response" | tail -n1)
    body=$(echo "$response" | head -n-1)

    if [ "$status_code" = "$expected_status" ]; then
        print_success "$description - Status: $status_code"
        echo "$body" | jq '.' 2>/dev/null || echo "$body"
        return 0
    else
        print_error "$description - Expected: $expected_status, Got: $status_code"
        echo "Response: $body"
        return 1
    fi
}

# Main test suite
print_section "MetricAI API Integration Tests"

# Test 1: Health Check
print_section "1. Health Check"
test_endpoint "GET" "/health" "" "200" "Health endpoint"

# Test 2: API Documentation
print_section "2. API Documentation"
doc_status=$(curl -s -o /dev/null -w "%{http_code}" "$API_URL/docs")
if [ "$doc_status" = "200" ]; then
    print_success "API documentation accessible"
else
    print_error "API documentation not accessible"
fi

# Test 3: User Registration
print_section "3. User Registration"
registration_data=$(cat <<EOF
{
  "email": "$TEST_EMAIL",
  "password": "$TEST_PASSWORD",
  "full_name": "Test User",
  "organization_name": "Test Organization"
}
EOF
)

registration_response=$(curl -s -X POST "$API_URL/api/v1/auth/register" \
    -H "Content-Type: application/json" \
    -d "$registration_data")

if echo "$registration_response" | jq -e '.email' > /dev/null 2>&1; then
    print_success "User registration successful"
    echo "$registration_response" | jq '.'
else
    print_error "User registration failed"
    echo "$registration_response"
fi

# Test 4: User Login
print_section "4. User Login"
login_data=$(cat <<EOF
{
  "email": "$TEST_EMAIL",
  "password": "$TEST_PASSWORD"
}
EOF
)

login_response=$(curl -s -X POST "$API_URL/api/v1/auth/login" \
    -H "Content-Type: application/json" \
    -d "$login_data")

ACCESS_TOKEN=$(echo "$login_response" | jq -r '.access_token')

if [ "$ACCESS_TOKEN" != "null" ] && [ -n "$ACCESS_TOKEN" ]; then
    print_success "User login successful - Token obtained"
    echo "Token: ${ACCESS_TOKEN:0:20}..."
else
    print_error "User login failed"
    echo "$login_response"
    exit 1
fi

# Test 5: Get Current User
print_section "5. Get Current User"
user_response=$(curl -s -X GET "$API_URL/api/v1/auth/me" \
    -H "Authorization: Bearer $ACCESS_TOKEN")

if echo "$user_response" | jq -e '.email' > /dev/null 2>&1; then
    print_success "Get current user successful"
    echo "$user_response" | jq '.'
else
    print_error "Get current user failed"
    echo "$user_response"
fi

# Test 6: Create Product
print_section "6. Create Product"
product_data=$(cat <<EOF
{
  "name": "Test Product",
  "description": "A test product for API testing",
  "website_url": "https://testproduct.com",
  "is_active": true
}
EOF
)

product_response=$(curl -s -X POST "$API_URL/api/v1/products/" \
    -H "Content-Type: application/json" \
    -H "Authorization: Bearer $ACCESS_TOKEN" \
    -d "$product_data")

PRODUCT_ID=$(echo "$product_response" | jq -r '.id')

if [ "$PRODUCT_ID" != "null" ] && [ -n "$PRODUCT_ID" ]; then
    print_success "Product creation successful - ID: $PRODUCT_ID"
    echo "$product_response" | jq '.'
else
    print_error "Product creation failed"
    echo "$product_response"
fi

# Test 7: List Products
print_section "7. List Products"
products_response=$(curl -s -X GET "$API_URL/api/v1/products/" \
    -H "Authorization: Bearer $ACCESS_TOKEN")

if echo "$products_response" | jq -e '.products' > /dev/null 2>&1; then
    print_success "List products successful"
    echo "$products_response" | jq '.products | length' | xargs echo "Number of products:"
else
    print_error "List products failed"
    echo "$products_response"
fi

# Test 8: Get Product
print_section "8. Get Product by ID"
if [ -n "$PRODUCT_ID" ] && [ "$PRODUCT_ID" != "null" ]; then
    get_product_response=$(curl -s -X GET "$API_URL/api/v1/products/$PRODUCT_ID" \
        -H "Authorization: Bearer $ACCESS_TOKEN")

    if echo "$get_product_response" | jq -e '.id' > /dev/null 2>&1; then
        print_success "Get product by ID successful"
        echo "$get_product_response" | jq '.'
    else
        print_error "Get product by ID failed"
        echo "$get_product_response"
    fi
fi

# Test 9: Create Prompt
print_section "9. Create Prompt"
if [ -n "$PRODUCT_ID" ] && [ "$PRODUCT_ID" != "null" ]; then
    prompt_data=$(cat <<EOF
{
  "product_id": $PRODUCT_ID,
  "name": "Feature Comparison",
  "template": "What are the main features of {product_name}?",
  "category": "features",
  "is_active": true,
  "priority": 5
}
EOF
)

    prompt_response=$(curl -s -X POST "$API_URL/api/v1/prompts/" \
        -H "Content-Type: application/json" \
        -H "Authorization: Bearer $ACCESS_TOKEN" \
        -d "$prompt_data")

    PROMPT_ID=$(echo "$prompt_response" | jq -r '.id')

    if [ "$PROMPT_ID" != "null" ] && [ -n "$PROMPT_ID" ]; then
        print_success "Prompt creation successful - ID: $PROMPT_ID"
        echo "$prompt_response" | jq '.'
    else
        print_error "Prompt creation failed"
        echo "$prompt_response"
    fi
fi

# Test 10: Test AI Integration (OpenAI)
print_section "10. Test AI Integration - OpenAI"
if [ -n "$PROMPT_ID" ] && [ "$PROMPT_ID" != "null" ]; then
    print_info "Executing prompt on OpenAI (this may take a moment)..."

    execute_data=$(cat <<EOF
{
  "prompt_id": $PROMPT_ID,
  "platforms": ["openai"]
}
EOF
)

    execute_response=$(curl -s -X POST "$API_URL/api/v1/tracking/execute" \
        -H "Content-Type: application/json" \
        -H "Authorization: Bearer $ACCESS_TOKEN" \
        -d "$execute_data")

    if echo "$execute_response" | jq -e '.results' > /dev/null 2>&1; then
        print_success "OpenAI execution successful"
        echo "$execute_response" | jq '.results[] | {platform, status, tokens_used}'
    else
        print_error "OpenAI execution failed"
        echo "$execute_response"
    fi
fi

# Test 11: Test AI Integration (Claude)
print_section "11. Test AI Integration - Claude"
if [ -n "$PROMPT_ID" ] && [ "$PROMPT_ID" != "null" ]; then
    print_info "Executing prompt on Claude (this may take a moment)..."

    execute_data=$(cat <<EOF
{
  "prompt_id": $PROMPT_ID,
  "platforms": ["anthropic"]
}
EOF
)

    execute_response=$(curl -s -X POST "$API_URL/api/v1/tracking/execute" \
        -H "Content-Type: application/json" \
        -H "Authorization: Bearer $ACCESS_TOKEN" \
        -d "$execute_data")

    if echo "$execute_response" | jq -e '.results' > /dev/null 2>&1; then
        print_success "Claude execution successful"
        echo "$execute_response" | jq '.results[] | {platform, status, tokens_used}'
    else
        print_error "Claude execution failed"
        echo "$execute_response"
    fi
fi

# Test 12: Test AI Integration (Perplexity)
print_section "12. Test AI Integration - Perplexity"
if [ -n "$PROMPT_ID" ] && [ "$PROMPT_ID" != "null" ]; then
    print_info "Executing prompt on Perplexity (this may take a moment)..."

    execute_data=$(cat <<EOF
{
  "prompt_id": $PROMPT_ID,
  "platforms": ["perplexity"]
}
EOF
)

    execute_response=$(curl -s -X POST "$API_URL/api/v1/tracking/execute" \
        -H "Content-Type: application/json" \
        -H "Authorization: Bearer $ACCESS_TOKEN" \
        -d "$execute_data")

    if echo "$execute_response" | jq -e '.results' > /dev/null 2>&1; then
        print_success "Perplexity execution successful"
        echo "$execute_response" | jq '.results[] | {platform, status, tokens_used}'
    else
        print_error "Perplexity execution failed"
        echo "$execute_response"
    fi
fi

# Test 13: List Prompt Executions
print_section "13. List Prompt Executions"
if [ -n "$PROMPT_ID" ] && [ "$PROMPT_ID" != "null" ]; then
    executions_response=$(curl -s -X GET "$API_URL/api/v1/prompts/$PROMPT_ID/executions" \
        -H "Authorization: Bearer $ACCESS_TOKEN")

    if echo "$executions_response" | jq -e '.executions' > /dev/null 2>&1; then
        print_success "List executions successful"
        echo "$executions_response" | jq '.executions | length' | xargs echo "Number of executions:"
        echo "$executions_response" | jq '.executions[] | {platform, status, executed_at}'
    else
        print_error "List executions failed"
        echo "$executions_response"
    fi
fi

# Test 14: Get Metrics
print_section "14. Get Product Metrics"
if [ -n "$PRODUCT_ID" ] && [ "$PRODUCT_ID" != "null" ]; then
    metrics_response=$(curl -s -X GET "$API_URL/api/v1/products/$PRODUCT_ID/metrics?days=7" \
        -H "Authorization: Bearer $ACCESS_TOKEN")

    if echo "$metrics_response" | jq -e '.' > /dev/null 2>&1; then
        print_success "Get metrics successful"
        echo "$metrics_response" | jq '.'
    else
        print_error "Get metrics failed"
        echo "$metrics_response"
    fi
fi

# Test Summary
print_section "Test Summary"
TOTAL_TESTS=$((TESTS_PASSED + TESTS_FAILED))
echo -e "${BLUE}Total Tests: $TOTAL_TESTS${NC}"
echo -e "${GREEN}Passed: $TESTS_PASSED${NC}"
echo -e "${RED}Failed: $TESTS_FAILED${NC}"

if [ $TESTS_FAILED -eq 0 ]; then
    echo ""
    print_success "All tests passed! 🎉"
    echo ""
    echo "Your MetricAI instance is fully operational!"
    echo ""
    echo "Created resources:"
    echo "  - User: $TEST_EMAIL"
    echo "  - Product ID: $PRODUCT_ID"
    echo "  - Prompt ID: $PROMPT_ID"
    echo ""
    exit 0
else
    echo ""
    print_error "Some tests failed. Please check the logs above."
    echo ""
    exit 1
fi
