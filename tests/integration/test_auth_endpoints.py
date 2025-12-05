"""
Integration tests for authentication endpoints.

Tests user registration, login, token refresh, and password management.
"""

import pytest
from fastapi.testclient import TestClient

from tests.conftest import create_test_user_data


pytestmark = pytest.mark.integration


class TestUserRegistration:
    """Test user registration endpoint."""

    def test_register_new_user_success(self, client):
        """Test successful user registration."""
        user_data = create_test_user_data(email="newuser@example.com")

        response = client.post("/api/v1/auth/register", json=user_data)

        assert response.status_code == 201
        data = response.json()
        assert data["email"] == "newuser@example.com"
        assert data["full_name"] == "Test User"
        assert "id" in data
        assert "default_organization_id" in data

    def test_register_duplicate_email(self, client, test_user):
        """Test registration with existing email."""
        user_data = create_test_user_data(email=test_user.email)

        response = client.post("/api/v1/auth/register", json=user_data)

        assert response.status_code == 400
        assert "already exists" in response.json()["detail"].lower()

    def test_register_invalid_email(self, client):
        """Test registration with invalid email."""
        user_data = create_test_user_data(email="invalid-email")

        response = client.post("/api/v1/auth/register", json=user_data)

        assert response.status_code == 422  # Validation error

    def test_register_weak_password(self, client):
        """Test registration with weak password."""
        user_data = create_test_user_data(password="weak")

        response = client.post("/api/v1/auth/register", json=user_data)

        assert response.status_code == 422  # Validation error

    def test_register_missing_fields(self, client):
        """Test registration with missing required fields."""
        response = client.post("/api/v1/auth/register", json={})

        assert response.status_code == 422


class TestUserLogin:
    """Test user login endpoint."""

    def test_login_success(self, client, test_user):
        """Test successful login."""
        login_data = {
            "email": test_user.email,
            "password": "testpassword123"
        }

        response = client.post("/api/v1/auth/login", json=login_data)

        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"
        assert "expires_in" in data

    def test_login_wrong_password(self, client, test_user):
        """Test login with wrong password."""
        login_data = {
            "email": test_user.email,
            "password": "wrongpassword"
        }

        response = client.post("/api/v1/auth/login", json=login_data)

        assert response.status_code == 401
        assert "incorrect" in response.json()["detail"].lower()

    def test_login_nonexistent_user(self, client):
        """Test login with non-existent email."""
        login_data = {
            "email": "nonexistent@example.com",
            "password": "somepassword"
        }

        response = client.post("/api/v1/auth/login", json=login_data)

        assert response.status_code == 401

    def test_login_inactive_user(self, client, test_user, db_session):
        """Test login with inactive user."""
        test_user.is_active = False
        db_session.commit()

        login_data = {
            "email": test_user.email,
            "password": "testpassword123"
        }

        response = client.post("/api/v1/auth/login", json=login_data)

        assert response.status_code == 403
        assert "inactive" in response.json()["detail"].lower()


class TestTokenRefresh:
    """Test token refresh endpoint."""

    def test_refresh_token_success(self, client, test_user_token):
        """Test successful token refresh."""
        # First login to get tokens
        from api.auth.jwt_handler import jwt_handler

        response = client.post(
            "/api/v1/auth/refresh",
            headers={"Authorization": f"Bearer {test_user_token}"}
        )

        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data

    def test_refresh_token_invalid(self, client):
        """Test token refresh with invalid token."""
        response = client.post(
            "/api/v1/auth/refresh",
            headers={"Authorization": "Bearer invalid_token"}
        )

        assert response.status_code == 401


class TestGetCurrentUser:
    """Test get current user endpoint."""

    def test_get_current_user_success(self, client, auth_headers, test_user):
        """Test getting current user info."""
        response = client.get("/api/v1/auth/me", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["email"] == test_user.email
        assert data["full_name"] == test_user.full_name
        assert "default_organization_id" in data

    def test_get_current_user_unauthorized(self, client):
        """Test getting current user without auth."""
        response = client.get("/api/v1/auth/me")

        assert response.status_code == 401 or response.status_code == 403


class TestLogout:
    """Test logout endpoint."""

    def test_logout_success(self, client, auth_headers):
        """Test successful logout."""
        response = client.post("/api/v1/auth/logout", headers=auth_headers)

        assert response.status_code == 204

    def test_logout_unauthorized(self, client):
        """Test logout without auth."""
        response = client.post("/api/v1/auth/logout")

        assert response.status_code == 401 or response.status_code == 403


class TestPasswordReset:
    """Test password reset endpoints."""

    def test_request_password_reset_success(self, client, test_user):
        """Test password reset request."""
        response = client.post(
            "/api/v1/auth/password-reset-request",
            json={"email": test_user.email}
        )

        assert response.status_code == 202
        # Should always return success for security

    def test_request_password_reset_nonexistent(self, client):
        """Test password reset for non-existent email."""
        response = client.post(
            "/api/v1/auth/password-reset-request",
            json={"email": "nonexistent@example.com"}
        )

        # Should still return success for security
        assert response.status_code == 202


class TestChangePassword:
    """Test change password endpoint."""

    def test_change_password_success(self, client, auth_headers):
        """Test successful password change."""
        password_data = {
            "current_password": "testpassword123",
            "new_password": "NewPassword123!"
        }

        response = client.post(
            "/api/v1/auth/change-password",
            json=password_data,
            headers=auth_headers
        )

        assert response.status_code == 200
        assert "success" in response.json()["message"].lower()

    def test_change_password_wrong_current(self, client, auth_headers):
        """Test password change with wrong current password."""
        password_data = {
            "current_password": "wrongpassword",
            "new_password": "NewPassword123!"
        }

        response = client.post(
            "/api/v1/auth/change-password",
            json=password_data,
            headers=auth_headers
        )

        assert response.status_code == 400
        assert "incorrect" in response.json()["detail"].lower()

    def test_change_password_unauthorized(self, client):
        """Test password change without auth."""
        password_data = {
            "current_password": "testpassword123",
            "new_password": "NewPassword123!"
        }

        response = client.post(
            "/api/v1/auth/change-password",
            json=password_data
        )

        assert response.status_code == 401 or response.status_code == 403
