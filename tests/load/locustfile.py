"""
Locust load testing for MetricAI API.

Run with: locust -f tests/load/locustfile.py --host=http://localhost:8000
"""

import random
import json
from locust import HttpUser, task, between, SequentialTaskSet
from locust.contrib.fasthttp import FastHttpUser


class AuthenticatedTaskSet(SequentialTaskSet):
    """Base task set with authentication."""

    def on_start(self):
        """Setup: Login and get token."""
        # Register a test user
        email = f"loadtest_{random.randint(1000, 9999)}@example.com"
        register_data = {
            "email": email,
            "password": "LoadTest123!",
            "full_name": "Load Test User",
            "organization_name": "Load Test Org"
        }

        register_response = self.client.post(
            "/api/v1/auth/register",
            json=register_data
        )

        if register_response.status_code == 201:
            # Login
            login_data = {
                "email": email,
                "password": "LoadTest123!"
            }

            login_response = self.client.post(
                "/api/v1/auth/login",
                json=login_data
            )

            if login_response.status_code == 200:
                token_data = login_response.json()
                self.token = token_data["access_token"]
                self.headers = {"Authorization": f"Bearer {self.token}"}
                self.product_id = None
                self.prompt_id = None
            else:
                self.token = None
                self.headers = {}
        else:
            self.token = None
            self.headers = {}


class ProductWorkflow(AuthenticatedTaskSet):
    """Simulate typical product management workflow."""

    @task(1)
    def create_product(self):
        """Create a new product."""
        if not self.headers:
            return

        product_data = {
            "name": f"Load Test Product {random.randint(1000, 9999)}",
            "description": "Product created during load testing",
            "website_url": "https://example.com",
            "is_active": True
        }

        with self.client.post(
            "/api/v1/products/",
            json=product_data,
            headers=self.headers,
            catch_response=True
        ) as response:
            if response.status_code == 201:
                self.product_id = response.json()["id"]
                response.success()
            else:
                response.failure(f"Failed to create product: {response.status_code}")

    @task(3)
    def list_products(self):
        """List all products."""
        if not self.headers:
            return

        with self.client.get(
            "/api/v1/products/?page=1&limit=20",
            headers=self.headers,
            catch_response=True
        ) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Failed to list products: {response.status_code}")

    @task(2)
    def get_product(self):
        """Get product details."""
        if not self.headers or not self.product_id:
            return

        with self.client.get(
            f"/api/v1/products/{self.product_id}",
            headers=self.headers,
            catch_response=True
        ) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Failed to get product: {response.status_code}")

    @task(1)
    def update_product(self):
        """Update product."""
        if not self.headers or not self.product_id:
            return

        update_data = {
            "description": f"Updated at load test {random.randint(1000, 9999)}"
        }

        with self.client.put(
            f"/api/v1/products/{self.product_id}",
            json=update_data,
            headers=self.headers,
            catch_response=True
        ) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Failed to update product: {response.status_code}")


class PromptWorkflow(AuthenticatedTaskSet):
    """Simulate prompt management workflow."""

    def on_start(self):
        """Setup: Create a product first."""
        super().on_start()

        if self.headers:
            # Create a product for prompts
            product_data = {
                "name": f"Prompt Test Product {random.randint(1000, 9999)}",
                "description": "Product for prompt testing",
                "website_url": "https://example.com",
                "is_active": True
            }

            response = self.client.post(
                "/api/v1/products/",
                json=product_data,
                headers=self.headers
            )

            if response.status_code == 201:
                self.product_id = response.json()["id"]

    @task(1)
    def create_prompt(self):
        """Create a new prompt."""
        if not self.headers or not self.product_id:
            return

        categories = ["features", "pricing", "comparison", "use_cases", "reviews"]
        prompt_data = {
            "product_id": self.product_id,
            "name": f"Load Test Prompt {random.randint(1000, 9999)}",
            "template": "What are the features of {product_name}?",
            "category": random.choice(categories),
            "is_active": True,
            "priority": random.randint(1, 10)
        }

        with self.client.post(
            "/api/v1/prompts/",
            json=prompt_data,
            headers=self.headers,
            catch_response=True
        ) as response:
            if response.status_code == 201:
                self.prompt_id = response.json()["id"]
                response.success()
            else:
                response.failure(f"Failed to create prompt: {response.status_code}")

    @task(3)
    def list_prompts(self):
        """List prompts."""
        if not self.headers:
            return

        with self.client.get(
            "/api/v1/prompts/?page=1&limit=20",
            headers=self.headers,
            catch_response=True
        ) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Failed to list prompts: {response.status_code}")

    @task(2)
    def get_prompt(self):
        """Get prompt details."""
        if not self.headers or not self.prompt_id:
            return

        with self.client.get(
            f"/api/v1/prompts/{self.prompt_id}",
            headers=self.headers,
            catch_response=True
        ) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Failed to get prompt: {response.status_code}")


class ReadOnlyUser(FastHttpUser):
    """User that only performs read operations (lighter load)."""

    wait_time = between(1, 3)

    def on_start(self):
        """Setup: Login."""
        # Use a shared read-only account
        login_data = {
            "email": "readonly@example.com",
            "password": "ReadOnly123!"
        }

        response = self.client.post(
            "/api/v1/auth/login",
            json=login_data
        )

        if response.status_code == 200:
            token_data = response.json()
            self.token = token_data["access_token"]
            self.headers = {"Authorization": f"Bearer {self.token}"}
        else:
            # Try to register if doesn't exist
            register_data = {
                "email": "readonly@example.com",
                "password": "ReadOnly123!",
                "full_name": "Read Only User",
                "organization_name": "Read Only Org"
            }
            self.client.post("/api/v1/auth/register", json=register_data)

            # Login again
            response = self.client.post("/api/v1/auth/login", json=login_data)
            if response.status_code == 200:
                token_data = response.json()
                self.token = token_data["access_token"]
                self.headers = {"Authorization": f"Bearer {self.token}"}

    @task(5)
    def list_products(self):
        """List products."""
        self.client.get(
            "/api/v1/products/?page=1&limit=20",
            headers=self.headers,
            name="/api/v1/products/"
        )

    @task(3)
    def list_prompts(self):
        """List prompts."""
        self.client.get(
            "/api/v1/prompts/?page=1&limit=20",
            headers=self.headers,
            name="/api/v1/prompts/"
        )

    @task(1)
    def get_current_user(self):
        """Get current user info."""
        self.client.get(
            "/api/v1/auth/me",
            headers=self.headers,
            name="/api/v1/auth/me"
        )


class StandardUser(FastHttpUser):
    """Standard user with mixed read/write operations."""

    wait_time = between(2, 5)
    tasks = [ProductWorkflow]


class PowerUser(FastHttpUser):
    """Power user with heavy prompt usage."""

    wait_time = between(1, 3)
    tasks = [PromptWorkflow]


class HealthCheckUser(FastHttpUser):
    """User that only checks health endpoints (monitoring simulation)."""

    wait_time = between(5, 10)

    @task
    def health_check(self):
        """Check health endpoint."""
        self.client.get("/health", name="/health")

    @task
    def status_check(self):
        """Check status endpoint."""
        self.client.get("/api/v1/status", name="/api/v1/status")
