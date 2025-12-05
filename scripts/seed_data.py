#!/usr/bin/env python3
"""
Seed the database with sample data for development and testing.

Usage:
    python scripts/seed_data.py
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path
from random import choice, randint, random

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from api.auth.security import pwd_context
from api.core.config import settings
from api.models import (
    Base,
    BrandMention,
    Competitor,
    Organization,
    OrganizationMember,
    Product,
    Prompt,
    PromptExecution,
    TrackingRun,
    User,
    VisibilityMetrics,
)


def seed_database():
    """Seed the database with sample data."""

    # Create database engine
    engine = create_engine(settings.DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)

    # Create tables
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()

    try:
        print("=" * 60)
        print("MetricAI - Database Seeding")
        print("=" * 60)
        print()

        # Check if data already exists
        if db.query(User).count() > 0:
            print("⚠️  Database already contains data!")
            response = input("Do you want to continue? This will add more data. (y/N): ")
            if response.lower() != 'y':
                print("Cancelled.")
                return

        print("Creating organizations...")

        # Create organizations
        orgs = []
        org_names = ["Acme Corp", "TechStart Inc", "DataFlow Systems", "CloudNine Solutions"]
        for name in org_names:
            org = Organization(name=name, is_active=True)
            db.add(org)
            orgs.append(org)
        db.flush()
        print(f"✅ Created {len(orgs)} organizations")

        print("Creating users...")

        # Create users
        users = []
        user_data = [
            ("alice@acme.com", "Alice Johnson", orgs[0], "admin"),
            ("bob@acme.com", "Bob Smith", orgs[0], "member"),
            ("charlie@techstart.com", "Charlie Brown", orgs[1], "admin"),
            ("diana@dataflow.com", "Diana Prince", orgs[2], "admin"),
            ("eve@cloudnine.com", "Eve Wilson", orgs[3], "admin"),
        ]

        for email, full_name, org, role in user_data:
            user = User(
                email=email,
                hashed_password=pwd_context.hash("password123"),
                full_name=full_name,
                is_active=True,
                is_superuser=False,
                default_organization_id=org.id,
            )
            db.add(user)
            users.append(user)

            # Add membership
            membership = OrganizationMember(
                organization_id=org.id,
                user_id=user.id,
                role=role,
            )
            db.add(membership)

        db.flush()
        print(f"✅ Created {len(users)} users")

        print("Creating competitors...")

        # Create competitors
        competitors = []
        competitor_names = [
            ("Asana", "https://asana.com"),
            ("Monday.com", "https://monday.com"),
            ("ClickUp", "https://clickup.com"),
            ("Jira", "https://atlassian.com/jira"),
            ("Trello", "https://trello.com"),
        ]

        for name, url in competitor_names:
            comp = Competitor(name=name, website_url=url, is_active=True)
            db.add(comp)
            competitors.append(comp)
        db.flush()
        print(f"✅ Created {len(competitors)} competitors")

        print("Creating products...")

        # Create products
        products = []
        product_data = [
            ("ProjectHub", "Collaborative project management platform", "https://projecthub.com", orgs[0]),
            ("TaskMaster Pro", "Advanced task tracking and team collaboration", "https://taskmasterpro.com", orgs[1]),
            ("WorkFlow Manager", "Streamline your workflow with AI-powered insights", "https://workflowmgr.com", orgs[2]),
            ("TeamSync", "Real-time team synchronization and planning", "https://teamsync.io", orgs[3]),
        ]

        for name, desc, url, org in product_data:
            product = Product(
                organization_id=org.id,
                name=name,
                description=desc,
                website_url=url,
                is_active=True,
            )
            db.add(product)
            products.append(product)

            # Add some competitors to products
            num_competitors = randint(2, 4)
            for comp in choice(competitors) for _ in range(num_competitors):
                if comp not in product.competitors:
                    product.competitors.append(comp)

        db.flush()
        print(f"✅ Created {len(products)} products")

        print("Creating prompts...")

        # Create prompts
        prompts = []
        prompt_templates = [
            ("Feature Comparison", "Compare the features of {product_name} with other project management tools", "features"),
            ("Pricing Analysis", "What are the pricing options for {product_name}?", "pricing"),
            ("Use Cases", "What are the best use cases for {product_name}?", "use_cases"),
            ("User Reviews", "What do users say about {product_name}?", "reviews"),
            ("Integration Options", "What integrations does {product_name} support?", "features"),
            ("Team Collaboration", "How does {product_name} help with team collaboration?", "features"),
            ("Getting Started", "How do I get started with {product_name}?", "onboarding"),
            ("Best Practices", "What are best practices for using {product_name}?", "best_practices"),
        ]

        for product in products:
            for name, template, category in prompt_templates:
                prompt = Prompt(
                    product_id=product.id,
                    name=name,
                    template=template,
                    category=category,
                    is_active=True,
                    priority=randint(1, 10),
                )
                db.add(prompt)
                prompts.append(prompt)

        db.flush()
        print(f"✅ Created {len(prompts)} prompts")

        print("Creating prompt executions and mentions...")

        # Create prompt executions with mentions
        platforms = ["openai", "anthropic", "google", "perplexity"]
        statuses = ["success", "success", "success", "failed"]  # Mostly successful
        sentiment_labels = ["positive", "neutral", "negative"]

        execution_count = 0
        mention_count = 0

        for product in products:
            product_prompts = [p for p in prompts if p.product_id == product.id]

            for prompt in product_prompts[:5]:  # Sample of prompts
                for platform in platforms:
                    execution = PromptExecution(
                        prompt_id=prompt.id,
                        platform=platform,
                        response_text=f"Sample response for {prompt.name} from {platform}",
                        tokens_used=randint(50, 500),
                        execution_time_ms=randint(100, 2000),
                        status=choice(statuses),
                        executed_at=datetime.utcnow() - timedelta(days=randint(0, 30)),
                    )
                    db.add(execution)
                    db.flush()
                    execution_count += 1

                    # Create brand mentions
                    if execution.status == "success":
                        # Mention for the product itself
                        mention = BrandMention(
                            execution_id=execution.id,
                            brand_name=product.name,
                            is_mentioned=random() > 0.3,  # 70% mentioned
                            is_competitor=False,
                            mention_count=randint(1, 5) if random() > 0.3 else 0,
                            position=randint(1, 10) if random() > 0.3 else None,
                            context=f"Context mentioning {product.name}",
                            sentiment_score=random(),
                            sentiment_label=choice(sentiment_labels),
                        )
                        db.add(mention)
                        mention_count += 1

                        # Mentions for competitors
                        for comp in product.competitors[:3]:
                            comp_mention = BrandMention(
                                execution_id=execution.id,
                                brand_name=comp.name,
                                is_mentioned=random() > 0.5,  # 50% mentioned
                                is_competitor=True,
                                mention_count=randint(1, 3) if random() > 0.5 else 0,
                                position=randint(1, 10) if random() > 0.5 else None,
                                sentiment_score=random(),
                                sentiment_label=choice(sentiment_labels),
                            )
                            db.add(comp_mention)
                            mention_count += 1

        db.flush()
        print(f"✅ Created {execution_count} prompt executions")
        print(f"✅ Created {mention_count} brand mentions")

        print("Creating visibility metrics...")

        # Create visibility metrics
        metrics_count = 0
        for product in products:
            for days_ago in range(30):
                metric_date = datetime.utcnow().date() - timedelta(days=days_ago)

                for platform in platforms:
                    metric = VisibilityMetrics(
                        product_id=product.id,
                        platform=platform,
                        metric_date=metric_date,
                        total_prompts=randint(10, 50),
                        mentioned_count=randint(5, 40),
                        average_position=random() * 10,
                        average_sentiment=random(),
                        visibility_score=random() * 100,
                    )
                    db.add(metric)
                    metrics_count += 1

        db.flush()
        print(f"✅ Created {metrics_count} visibility metrics")

        print("Creating tracking runs...")

        # Create tracking runs
        run_count = 0
        for product in products:
            for days_ago in [0, 1, 2, 7, 14]:
                run = TrackingRun(
                    product_id=product.id,
                    status="completed" if days_ago > 0 else "running",
                    total_prompts=randint(20, 50),
                    completed_prompts=randint(15, 45),
                    failed_prompts=randint(0, 5),
                    started_at=datetime.utcnow() - timedelta(days=days_ago),
                    completed_at=datetime.utcnow() - timedelta(days=days_ago, hours=-2) if days_ago > 0 else None,
                )
                db.add(run)
                run_count += 1

        db.flush()
        print(f"✅ Created {run_count} tracking runs")

        # Commit all changes
        db.commit()

        print()
        print("=" * 60)
        print("✅ Database seeding completed successfully!")
        print("=" * 60)
        print()
        print("Sample credentials:")
        print("  Email: alice@acme.com")
        print("  Password: password123")
        print()
        print("You can now login and explore the application.")

    except Exception as e:
        db.rollback()
        print(f"❌ Error seeding database: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    finally:
        db.close()


def main():
    """Main function."""
    seed_database()


if __name__ == "__main__":
    main()
