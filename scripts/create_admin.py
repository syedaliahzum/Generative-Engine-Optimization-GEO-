#!/usr/bin/env python3
"""
Create an admin user for MetricAI.

Usage:
    python scripts/create_admin.py
    # Or with environment variables:
    ADMIN_EMAIL=admin@example.com ADMIN_PASSWORD=secret python scripts/create_admin.py
"""

import os
import sys
from getpass import getpass
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from api.auth.security import pwd_context
from api.core.config import settings
from api.models import Base, Organization, OrganizationMember, User


def create_admin_user(
    email: str,
    password: str,
    full_name: str = "Admin User",
    organization_name: str = "Admin Organization",
):
    """Create an admin user with an organization."""

    # Create database engine
    engine = create_engine(settings.DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)

    # Create tables if they don't exist
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()

    try:
        # Check if user already exists
        existing_user = db.query(User).filter(User.email == email).first()
        if existing_user:
            print(f"❌ User with email {email} already exists!")
            return False

        # Create organization
        org = Organization(
            name=organization_name,
            is_active=True,
        )
        db.add(org)
        db.flush()

        # Create admin user
        hashed_password = pwd_context.hash(password)
        user = User(
            email=email,
            hashed_password=hashed_password,
            full_name=full_name,
            is_active=True,
            is_superuser=True,
            default_organization_id=org.id,
        )
        db.add(user)
        db.flush()

        # Add user to organization as admin
        membership = OrganizationMember(
            organization_id=org.id,
            user_id=user.id,
            role="admin",
        )
        db.add(membership)

        db.commit()

        print("✅ Admin user created successfully!")
        print(f"   Email: {email}")
        print(f"   Name: {full_name}")
        print(f"   Organization: {organization_name}")
        print(f"   Superuser: Yes")
        print("\nYou can now login with these credentials.")

        return True

    except Exception as e:
        db.rollback()
        print(f"❌ Error creating admin user: {e}")
        return False

    finally:
        db.close()


def main():
    """Main function to create admin user."""

    print("=" * 60)
    print("MetricAI - Create Admin User")
    print("=" * 60)
    print()

    # Get email from environment or prompt
    email = os.getenv("ADMIN_EMAIL")
    if not email:
        email = input("Admin email: ").strip()
        if not email:
            print("❌ Email is required!")
            sys.exit(1)

    # Get password from environment or prompt
    password = os.getenv("ADMIN_PASSWORD")
    if not password:
        password = getpass("Admin password: ")
        password_confirm = getpass("Confirm password: ")

        if password != password_confirm:
            print("❌ Passwords do not match!")
            sys.exit(1)

        if len(password) < 8:
            print("❌ Password must be at least 8 characters!")
            sys.exit(1)

    # Get optional fields
    full_name = os.getenv("ADMIN_NAME") or input("Full name (default: Admin User): ").strip() or "Admin User"
    organization_name = os.getenv("ADMIN_ORG") or input("Organization name (default: Admin Organization): ").strip() or "Admin Organization"

    print()
    print("Creating admin user...")

    success = create_admin_user(
        email=email,
        password=password,
        full_name=full_name,
        organization_name=organization_name,
    )

    if not success:
        sys.exit(1)


if __name__ == "__main__":
    main()
