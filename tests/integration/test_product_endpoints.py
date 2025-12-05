"""
Integration tests for product endpoints.

Tests product CRUD operations and competitor management.
"""

import pytest
from fastapi.testclient import TestClient

from tests.conftest import create_test_product_data


pytestmark = pytest.mark.integration


class TestProductCreate:
    """Test product creation endpoint."""

    def test_create_product_success(self, client, auth_headers):
        """Test successful product creation."""
        product_data = create_test_product_data(name="New Product")

        response = client.post(
            "/api/v1/products/",
            json=product_data,
            headers=auth_headers
        )

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "New Product"
        assert "id" in data
        assert data["is_active"] == True

    def test_create_product_unauthorized(self, client):
        """Test product creation without auth."""
        product_data = create_test_product_data()

        response = client.post("/api/v1/products/", json=product_data)

        assert response.status_code == 401 or response.status_code == 403

    def test_create_product_duplicate_name(self, client, auth_headers, test_product):
        """Test creating product with duplicate name."""
        product_data = create_test_product_data(name=test_product.name)

        response = client.post(
            "/api/v1/products/",
            json=product_data,
            headers=auth_headers
        )

        assert response.status_code == 400

    def test_create_product_invalid_url(self, client, auth_headers):
        """Test creating product with invalid website URL."""
        product_data = create_test_product_data(website_url="not-a-valid-url")

        response = client.post(
            "/api/v1/products/",
            json=product_data,
            headers=auth_headers
        )

        assert response.status_code == 422  # Validation error


class TestProductList:
    """Test product listing endpoint."""

    def test_list_products_success(self, client, auth_headers, test_product):
        """Test successful product listing."""
        response = client.get("/api/v1/products/", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert "products" in data
        assert "total" in data
        assert len(data["products"]) > 0

    def test_list_products_pagination(self, client, auth_headers, test_product):
        """Test product listing with pagination."""
        response = client.get(
            "/api/v1/products/?page=1&limit=10",
            headers=auth_headers
        )

        assert response.status_code == 200
        data = response.json()
        assert "page" in data
        assert "limit" in data
        assert data["page"] == 1
        assert data["limit"] == 10

    def test_list_products_filter_active(self, client, auth_headers, test_product):
        """Test filtering products by active status."""
        response = client.get(
            "/api/v1/products/?is_active=true",
            headers=auth_headers
        )

        assert response.status_code == 200
        data = response.json()
        assert all(p["is_active"] for p in data["products"])

    def test_list_products_search(self, client, auth_headers, test_product):
        """Test searching products."""
        response = client.get(
            f"/api/v1/products/?search={test_product.name}",
            headers=auth_headers
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data["products"]) > 0

    def test_list_products_unauthorized(self, client):
        """Test listing products without auth."""
        response = client.get("/api/v1/products/")

        assert response.status_code == 401 or response.status_code == 403


class TestProductGet:
    """Test get single product endpoint."""

    def test_get_product_success(self, client, auth_headers, test_product):
        """Test getting product by ID."""
        response = client.get(
            f"/api/v1/products/{test_product.id}",
            headers=auth_headers
        )

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == test_product.id
        assert data["name"] == test_product.name

    def test_get_product_not_found(self, client, auth_headers):
        """Test getting non-existent product."""
        response = client.get(
            "/api/v1/products/99999",
            headers=auth_headers
        )

        assert response.status_code == 404

    def test_get_product_unauthorized(self, client, test_product):
        """Test getting product without auth."""
        response = client.get(f"/api/v1/products/{test_product.id}")

        assert response.status_code == 401 or response.status_code == 403


class TestProductUpdate:
    """Test product update endpoint."""

    def test_update_product_success(self, client, auth_headers, test_product):
        """Test successful product update."""
        update_data = {
            "name": "Updated Product Name",
            "description": "Updated description"
        }

        response = client.put(
            f"/api/v1/products/{test_product.id}",
            json=update_data,
            headers=auth_headers
        )

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Product Name"
        assert data["description"] == "Updated description"

    def test_update_product_not_found(self, client, auth_headers):
        """Test updating non-existent product."""
        update_data = {"name": "New Name"}

        response = client.put(
            "/api/v1/products/99999",
            json=update_data,
            headers=auth_headers
        )

        assert response.status_code == 404

    def test_update_product_unauthorized(self, client, test_product):
        """Test updating product without auth."""
        update_data = {"name": "New Name"}

        response = client.put(
            f"/api/v1/products/{test_product.id}",
            json=update_data
        )

        assert response.status_code == 401 or response.status_code == 403


class TestProductDelete:
    """Test product deletion endpoint."""

    def test_delete_product_success(self, client, auth_headers, test_product):
        """Test successful product deletion."""
        response = client.delete(
            f"/api/v1/products/{test_product.id}",
            headers=auth_headers
        )

        assert response.status_code == 204

        # Verify product is deleted
        get_response = client.get(
            f"/api/v1/products/{test_product.id}",
            headers=auth_headers
        )
        assert get_response.status_code == 404

    def test_delete_product_not_found(self, client, auth_headers):
        """Test deleting non-existent product."""
        response = client.delete(
            "/api/v1/products/99999",
            headers=auth_headers
        )

        assert response.status_code == 404

    def test_delete_product_unauthorized(self, client, test_product):
        """Test deleting product without auth."""
        response = client.delete(f"/api/v1/products/{test_product.id}")

        assert response.status_code == 401 or response.status_code == 403


class TestCompetitorManagement:
    """Test competitor management endpoints."""

    def test_add_competitor_success(self, client, auth_headers, test_product):
        """Test adding competitor to product."""
        competitor_data = {
            "name": "New Competitor",
            "website_url": "https://competitor.com"
        }

        response = client.post(
            f"/api/v1/products/{test_product.id}/competitors",
            json=competitor_data,
            headers=auth_headers
        )

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "New Competitor"

    def test_remove_competitor_success(self, client, auth_headers, test_product, test_competitor, db_session):
        """Test removing competitor from product."""
        # First add competitor to product
        test_product.competitors.append(test_competitor)
        db_session.commit()

        response = client.delete(
            f"/api/v1/products/{test_product.id}/competitors/{test_competitor.id}",
            headers=auth_headers
        )

        assert response.status_code == 204

    def test_list_all_competitors(self, client, auth_headers, test_competitor):
        """Test listing all competitors."""
        response = client.get(
            "/api/v1/products/competitors/all",
            headers=auth_headers
        )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) > 0
