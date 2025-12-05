"""
Web scraping tasks for MetricAI.

Uses Playwright for website content extraction and analysis.
"""

from typing import Dict, Any, List, Optional
from datetime import datetime
import asyncio
import hashlib
import json

from celery import current_task
from workers.celery_config import celery_app
from playwright.async_api import async_playwright, Page, Browser, TimeoutError as PlaywrightTimeout
from bs4 import BeautifulSoup

from api.database import get_db_context
from api.models.product import Product, Competitor
from api.models.metrics import AIReadinessResult
from api.models.recommendation import Recommendation
from api.core.cache import CacheService
from shared.config import settings
import httpx
from urllib.parse import urlparse, urljoin

import logging
logger = logging.getLogger(__name__)


class WebScraper:
    """Production-grade web scraper using Playwright."""

    def __init__(self):
        self.cache = CacheService()
        self.browser: Optional[Browser] = None
        self.context = None

    async def __aenter__(self):
        """Initialize browser on context entry."""
        await self.initialize()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Cleanup browser on context exit."""
        await self.cleanup()

    async def initialize(self):
        """Initialize Playwright browser."""
        try:
            self.playwright = await async_playwright().start()
            self.browser = await self.playwright.chromium.launch(
                headless=True,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--disable-dev-shm-usage",
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-web-security",
                    "--disable-features=IsolateOrigins,site-per-process"
                ]
            )
            self.context = await self.browser.new_context(
                viewport={"width": 1920, "height": 1080},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                ignore_https_errors=True
            )
            logger.info("Playwright browser initialized")
        except Exception as e:
            logger.error(f"Failed to initialize browser: {str(e)}")
            raise

    async def cleanup(self):
        """Clean up browser resources."""
        try:
            if self.context:
                await self.context.close()
            if self.browser:
                await self.browser.close()
            if hasattr(self, 'playwright'):
                await self.playwright.stop()
            logger.info("Playwright browser cleaned up")
        except Exception as e:
            logger.error(f"Error during browser cleanup: {str(e)}")

    async def scrape_page(
        self,
        url: str,
        wait_selector: Optional[str] = None,
        execute_js: Optional[str] = None,
        screenshot: bool = False
    ) -> Dict[str, Any]:
        """
        Scrape a single page.

        Args:
            url: URL to scrape
            wait_selector: CSS selector to wait for
            execute_js: JavaScript to execute on page
            screenshot: Whether to take a screenshot

        Returns:
            Scraped content and metadata
        """
        page: Optional[Page] = None

        try:
            # Create new page
            page = await self.context.new_page()

            # Set additional headers to avoid detection
            await page.set_extra_http_headers({
                "Accept-Language": "en-US,en;q=0.9",
                "Accept-Encoding": "gzip, deflate, br",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
            })

            # Navigate to URL
            response = await page.goto(
                url,
                wait_until="networkidle",
                timeout=30000
            )

            if not response or response.status >= 400:
                raise Exception(f"Failed to load page: HTTP {response.status if response else 'No response'}")

            # Wait for specific element if specified
            if wait_selector:
                await page.wait_for_selector(wait_selector, timeout=10000)

            # Execute JavaScript if provided
            js_result = None
            if execute_js:
                js_result = await page.evaluate(execute_js)

            # Get page content
            content = await page.content()
            title = await page.title()
            url = page.url  # Get final URL after redirects

            # Take screenshot if requested
            screenshot_data = None
            if screenshot:
                screenshot_data = await page.screenshot(full_page=True)

            # Extract text content
            text_content = await page.evaluate("""
                () => {
                    // Remove script and style elements
                    const scripts = document.querySelectorAll('script, style');
                    scripts.forEach(el => el.remove());

                    // Get text content
                    return document.body ? document.body.innerText : '';
                }
            """)

            # Extract metadata
            metadata = await page.evaluate("""
                () => {
                    const meta = {};

                    // Get meta tags
                    document.querySelectorAll('meta').forEach(tag => {
                        const name = tag.getAttribute('name') || tag.getAttribute('property');
                        const content = tag.getAttribute('content');
                        if (name && content) {
                            meta[name] = content;
                        }
                    });

                    // Get structured data
                    const ldJson = document.querySelector('script[type="application/ld+json"]');
                    if (ldJson) {
                        try {
                            meta.structured_data = JSON.parse(ldJson.textContent);
                        } catch (e) {}
                    }

                    return meta;
                }
            """)

            return {
                "success": True,
                "url": url,
                "title": title,
                "content": content,
                "text": text_content,
                "metadata": metadata,
                "js_result": js_result,
                "screenshot": screenshot_data,
                "timestamp": datetime.utcnow().isoformat()
            }

        except PlaywrightTimeout:
            logger.error(f"Timeout while scraping {url}")
            return {
                "success": False,
                "url": url,
                "error": "Page load timeout",
                "timestamp": datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error scraping {url}: {str(e)}")
            return {
                "success": False,
                "url": url,
                "error": str(e),
                "timestamp": datetime.utcnow().isoformat()
            }

        finally:
            if page:
                await page.close()

    async def scrape_multiple(
        self,
        urls: List[str],
        max_concurrent: int = 5
    ) -> List[Dict[str, Any]]:
        """
        Scrape multiple URLs concurrently.

        Args:
            urls: List of URLs to scrape
            max_concurrent: Maximum concurrent pages

        Returns:
            List of scraping results
        """
        semaphore = asyncio.Semaphore(max_concurrent)

        async def scrape_with_limit(url):
            async with semaphore:
                return await self.scrape_page(url)

        tasks = [scrape_with_limit(url) for url in urls]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Handle exceptions in results
        processed_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                processed_results.append({
                    "success": False,
                    "url": urls[i],
                    "error": str(result),
                    "timestamp": datetime.utcnow().isoformat()
                })
            else:
                processed_results.append(result)

        return processed_results


async def check_robots_txt_ai_rules(base_url: str) -> Dict[str, Any]:
    """
    Check robots.txt for AI crawler rules.

    Args:
        base_url: Base URL of the website

    Returns:
        Dictionary with robots.txt AI rules analysis
    """
    try:
        parsed_url = urlparse(base_url)
        robots_url = f"{parsed_url.scheme}://{parsed_url.netloc}/robots.txt"

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(robots_url, follow_redirects=True)

            if response.status_code != 200:
                return {
                    "exists": False,
                    "ai_rules": {},
                    "recommendations": [{
                        "category": "robots_txt",
                        "priority": "high",
                        "message": "No robots.txt file found. Create one to control AI crawler access.",
                        "implementation": "Create a /robots.txt file at your website root with AI crawler rules."
                    }]
                }

            content = response.text
            ai_bots = {
                "GPTBot": {"company": "OpenAI", "platform": "ChatGPT"},
                "ClaudeBot": {"company": "Anthropic", "platform": "Claude"},
                "Google-Extended": {"company": "Google", "platform": "Gemini"},
                "PerplexityBot": {"company": "Perplexity", "platform": "Perplexity"},
                "cohere-ai": {"company": "Cohere", "platform": "Cohere"}
            }

            ai_rules = {}
            has_any_ai_rules = False

            # Parse robots.txt for AI bot rules
            current_agent = None
            for line in content.split('\n'):
                line = line.strip()

                if line.lower().startswith('user-agent:'):
                    agent = line.split(':', 1)[1].strip()
                    if agent in ai_bots or agent == '*':
                        current_agent = agent
                        if agent != '*':
                            has_any_ai_rules = True
                            ai_rules[agent] = {"allow": [], "disallow": []}

                elif current_agent and line.lower().startswith('allow:'):
                    path = line.split(':', 1)[1].strip()
                    if current_agent == '*':
                        # Apply to all AI bots that don't have specific rules
                        for bot in ai_bots:
                            if bot not in ai_rules:
                                ai_rules[bot] = {"allow": [path], "disallow": []}
                    else:
                        ai_rules[current_agent]["allow"].append(path)

                elif current_agent and line.lower().startswith('disallow:'):
                    path = line.split(':', 1)[1].strip()
                    if current_agent == '*':
                        # Apply to all AI bots that don't have specific rules
                        for bot in ai_bots:
                            if bot not in ai_rules:
                                ai_rules[bot] = {"allow": [], "disallow": [path]}
                    else:
                        ai_rules[current_agent]["disallow"].append(path)

            # Generate recommendations based on findings
            recommendations = []

            if not has_any_ai_rules:
                recommendations.append({
                    "category": "robots_txt",
                    "priority": "high",
                    "message": "No AI crawler rules found in robots.txt. Add rules to explicitly control AI access.",
                    "implementation": f"Add the following to your robots.txt:\n\nUser-agent: GPTBot\nAllow: /\n\nUser-agent: ClaudeBot\nAllow: /"
                })
            else:
                # Check if any AI bots are blocked
                blocked_bots = []
                for bot, rules in ai_rules.items():
                    if "/" in rules["disallow"] and "/" not in rules["allow"]:
                        blocked_bots.append(f"{bot} ({ai_bots[bot]['platform']})")

                if blocked_bots:
                    recommendations.append({
                        "category": "robots_txt",
                        "priority": "critical",
                        "message": f"You are blocking AI crawlers: {', '.join(blocked_bots)}. This prevents your content from appearing in AI responses.",
                        "implementation": f"Change 'Disallow: /' to 'Allow: /' for these bots in your robots.txt to allow AI visibility."
                    })

            return {
                "exists": True,
                "has_ai_rules": has_any_ai_rules,
                "ai_rules": ai_rules,
                "recommendations": recommendations
            }

    except Exception as e:
        logger.error(f"Error checking robots.txt: {str(e)}")
        return {
            "exists": False,
            "error": str(e),
            "ai_rules": {},
            "recommendations": [{
                "category": "robots_txt",
                "priority": "medium",
                "message": "Could not check robots.txt. Ensure your site is accessible.",
                "implementation": "Verify your robots.txt file is accessible at /robots.txt"
            }]
        }


async def check_sitemap_xml(base_url: str) -> Dict[str, Any]:
    """
    Check if website has a sitemap.xml file.

    Args:
        base_url: Base URL of the website

    Returns:
        Dictionary with sitemap analysis
    """
    try:
        parsed_url = urlparse(base_url)
        sitemap_url = f"{parsed_url.scheme}://{parsed_url.netloc}/sitemap.xml"

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(sitemap_url, follow_redirects=True)

            if response.status_code == 200 and 'xml' in response.headers.get('content-type', '').lower():
                # Basic validation that it's XML
                if '<urlset' in response.text or '<sitemapindex' in response.text:
                    return {
                        "exists": True,
                        "url": sitemap_url,
                        "recommendations": []
                    }

            return {
                "exists": False,
                "recommendations": [{
                    "category": "sitemap",
                    "priority": "medium",
                    "message": "No sitemap.xml found. Add one to help AI crawlers discover all your content.",
                    "implementation": "Create a sitemap.xml file listing all important pages on your website."
                }]
            }

    except Exception as e:
        logger.error(f"Error checking sitemap.xml: {str(e)}")
        return {
            "exists": False,
            "error": str(e),
            "recommendations": [{
                "category": "sitemap",
                "priority": "low",
                "message": "Could not verify sitemap.xml existence.",
                "implementation": "Add a sitemap.xml file at your website root."
            }]
        }


async def check_llms_txt(base_url: str) -> Dict[str, Any]:
    """
    Check if website has an llms.txt file (emerging standard).

    Args:
        base_url: Base URL of the website

    Returns:
        Dictionary with llms.txt analysis
    """
    try:
        parsed_url = urlparse(base_url)
        llms_url = f"{parsed_url.scheme}://{parsed_url.netloc}/llms.txt"

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(llms_url, follow_redirects=True)

            if response.status_code == 200:
                content = response.text
                # Basic validation that it contains LLM instructions
                if len(content) > 10 and ('llm' in content.lower() or 'ai' in content.lower() or 'language model' in content.lower()):
                    return {
                        "exists": True,
                        "content": content[:500],  # First 500 chars
                        "recommendations": []
                    }
                else:
                    return {
                        "exists": True,
                        "valid": False,
                        "recommendations": [{
                            "category": "llms_txt",
                            "priority": "low",
                            "message": "llms.txt file exists but appears empty or invalid. Add LLM instructions.",
                            "implementation": "Add clear instructions for AI models in your llms.txt file."
                        }]
                    }

            return {
                "exists": False,
                "recommendations": [{
                    "category": "llms_txt",
                    "priority": "low",
                    "message": "Consider adding an llms.txt file (emerging standard for AI instructions).",
                    "implementation": "Create /llms.txt with instructions about your product/service for AI models. Note: This is a new standard with limited adoption."
                }]
            }

    except Exception as e:
        logger.error(f"Error checking llms.txt: {str(e)}")
        return {
            "exists": False,
            "error": str(e),
            "recommendations": []  # Don't recommend if we can't check
        }


def generate_recommendation_title(rec_data: Dict[str, Any]) -> str:
    """Generate a user-friendly title for a recommendation."""
    category_titles = {
        "robots_txt": {
            "critical": "Fix AI Crawler Blocking",
            "high": "Configure AI Crawler Access",
            "medium": "Optimize robots.txt for AI",
            "low": "Review robots.txt Settings"
        },
        "sitemap": {
            "high": "Add XML Sitemap",
            "medium": "Create Sitemap for Better Discovery",
            "low": "Consider Adding Sitemap"
        },
        "llms_txt": {
            "high": "Add LLM Instructions File",
            "medium": "Create llms.txt File",
            "low": "Consider llms.txt Standard"
        },
        "structured_data": {
            "high": "Add Structured Data Markup",
            "medium": "Implement JSON-LD Schema",
            "low": "Enhance Structured Data"
        },
        "meta_tags": {
            "high": "Add Essential Meta Tags",
            "medium": "Improve Meta Tag Coverage",
            "low": "Optimize Meta Tags"
        },
        "content": {
            "high": "Improve Content Quality",
            "medium": "Enhance Content Depth",
            "low": "Optimize Content Structure"
        }
    }

    category = rec_data.get("category", "general")
    priority = rec_data.get("priority", "medium")

    if category in category_titles and priority in category_titles[category]:
        return category_titles[category][priority]

    # Fallback: extract from message
    message = rec_data.get("message", "")
    if message:
        # Take first sentence or first 50 chars
        title = message.split('.')[0][:50]
        return title if len(title) > 10 else "Website Optimization Needed"

    return "Website Optimization Recommendation"


def calculate_impact_score(rec_data: Dict[str, Any]) -> float:
    """Calculate impact score based on category and priority."""
    impact_map = {
        "critical": {"base": 90, "multiplier": 1.0},
        "high": {"base": 70, "multiplier": 0.9},
        "medium": {"base": 50, "multiplier": 0.8},
        "low": {"base": 30, "multiplier": 0.7}
    }

    category_weights = {
        "robots_txt": 1.2,  # Very high impact on AI visibility
        "structured_data": 1.1,
        "meta_tags": 0.9,
        "content": 1.0,
        "sitemap": 0.8,
        "llms_txt": 0.6  # Lower impact as it's not widely adopted
    }

    priority = rec_data.get("priority", "medium")
    category = rec_data.get("category", "general")

    base_score = impact_map.get(priority, impact_map["medium"])["base"]
    category_weight = category_weights.get(category, 1.0)

    return min(100, base_score * category_weight)


def calculate_effort_score(rec_data: Dict[str, Any]) -> float:
    """Calculate implementation effort score."""
    effort_map = {
        "robots_txt": 20,  # Easy to implement
        "sitemap": 40,  # Moderate effort
        "llms_txt": 15,  # Very easy
        "structured_data": 70,  # Requires technical knowledge
        "meta_tags": 30,  # Relatively easy
        "content": 60  # Requires content creation
    }

    category = rec_data.get("category", "general")
    return effort_map.get(category, 50)


@celery_app.task(bind=True, name="workers.tasks.scraping.scrape_website")
def scrape_website(
    self,
    url: str,
    options: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Scrape a website for content.

    Args:
        url: Website URL to scrape
        options: Scraping options (wait_selector, execute_js, screenshot)

    Returns:
        Scraped content and metadata
    """
    logger.info(f"Starting website scraping for {url}")

    # Check cache first
    cache_key = f"scrape:{hashlib.md5(url.encode()).hexdigest()}"
    cache_manager = CacheService()

    # Run async scraping
    async def run_scraping():
        cached = await cache_manager.get(cache_key)
        if cached and not (options and options.get("force_refresh")):
            logger.info(f"Returning cached content for {url}")
            return cached

        async with WebScraper() as scraper:
            result = await scraper.scrape_page(
                url=url,
                wait_selector=options.get("wait_selector") if options else None,
                execute_js=options.get("execute_js") if options else None,
                screenshot=options.get("screenshot", False) if options else False
            )

            # Cache successful results
            if result.get("success"):
                await cache_manager.set(
                    cache_key,
                    result,
                    ttl=settings.SCRAPING_CACHE_TTL or 3600
                )

            return result

    # Run async function in sync context
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        result = loop.run_until_complete(run_scraping())
        logger.info(f"Scraping completed for {url}: success={result.get('success')}")
        return result
    finally:
        loop.close()


@celery_app.task(bind=True, name="workers.tasks.scraping.analyze_website_ai_readiness")
def analyze_website_ai_readiness(
    self,
    product_id: int,
    force_refresh: bool = False
) -> Dict[str, Any]:
    """
    Analyze a product's website for AI readiness.

    Checks for structured data, SEO optimization, and content quality.

    Args:
        product_id: Product ID to analyze
        force_refresh: Force refresh even if cached

    Returns:
        AI readiness analysis results
    """
    with get_db_context() as db:
        try:
            # Get product
            product = db.query(Product).filter(Product.id == product_id).first()
            if not product or not product.domain:
                raise ValueError(f"Product {product_id} not found or has no domain URL")

            logger.info(f"Analyzing AI readiness for {product.name} ({product.domain})")

            # Ensure domain has protocol
            website_url = product.domain
            if not website_url.startswith(('http://', 'https://')):
                website_url = f"https://{website_url}"

            # Scrape website
            scrape_result = scrape_website.apply_async(
                args=[website_url],
                kwargs={"options": {"screenshot": True, "force_refresh": force_refresh}}
            ).get()

            if not scrape_result.get("success"):
                raise Exception(f"Failed to scrape website: {scrape_result.get('error')}")

            # Analyze content
            analysis = {
                "product_id": product_id,
                "website_url": website_url,
                "analysis_date": datetime.utcnow(),
                "scores": {},
                "recommendations": [],
                "structured_data": False,
                "meta_tags": {}
            }

            content = scrape_result.get("content", "")
            metadata = scrape_result.get("metadata", {})

            # Parse HTML
            soup = BeautifulSoup(content, "html.parser")

            # Check for structured data
            if metadata.get("structured_data"):
                analysis["structured_data"] = True
                analysis["scores"]["structured_data"] = 100
            else:
                analysis["scores"]["structured_data"] = 0
                analysis["recommendations"].append({
                    "category": "structured_data",
                    "priority": "high",
                    "message": "Add JSON-LD structured data to help AI understand your content"
                })

            # Check meta tags
            important_meta = ["description", "og:title", "og:description", "twitter:card"]
            meta_score = 0

            for meta_tag in important_meta:
                if metadata.get(meta_tag):
                    meta_score += 25
                    analysis["meta_tags"][meta_tag] = True
                else:
                    analysis["meta_tags"][meta_tag] = False
                    analysis["recommendations"].append({
                        "category": "meta_tags",
                        "priority": "medium",
                        "message": f"Add {meta_tag} meta tag for better AI comprehension"
                    })

            analysis["scores"]["meta_tags"] = meta_score

            # Check content quality
            text_content = scrape_result.get("text", "")
            word_count = len(text_content.split())

            if word_count < 300:
                analysis["scores"]["content_quality"] = 25
                analysis["recommendations"].append({
                    "category": "content",
                    "priority": "high",
                    "message": "Add more detailed content (at least 300 words) to help AI understand your product"
                })
            elif word_count < 1000:
                analysis["scores"]["content_quality"] = 50
                analysis["recommendations"].append({
                    "category": "content",
                    "priority": "medium",
                    "message": "Consider adding more comprehensive content for better AI visibility"
                })
            else:
                analysis["scores"]["content_quality"] = 100

            # Check for FAQ section
            faq_indicators = ["faq", "frequently asked", "questions", "q&a"]
            has_faq = any(indicator in text_content.lower() for indicator in faq_indicators)

            if has_faq:
                analysis["scores"]["faq"] = 100
            else:
                analysis["scores"]["faq"] = 0
                analysis["recommendations"].append({
                    "category": "content",
                    "priority": "medium",
                    "message": "Add an FAQ section to answer common questions AI models might encounter"
                })

            # Check for product features section
            features_indicators = ["features", "capabilities", "benefits", "what we offer"]
            has_features = any(indicator in text_content.lower() for indicator in features_indicators)

            if has_features:
                analysis["scores"]["features"] = 100
            else:
                analysis["scores"]["features"] = 0
                analysis["recommendations"].append({
                    "category": "content",
                    "priority": "high",
                    "message": "Clearly list product features and capabilities for AI to reference"
                })

            # Run async checks for robots.txt, sitemap.xml, and llms.txt
            async def run_file_checks():
                """Run all file checks concurrently."""
                robots_check = await check_robots_txt_ai_rules(website_url)
                sitemap_check = await check_sitemap_xml(website_url)
                llms_check = await check_llms_txt(website_url)
                return robots_check, sitemap_check, llms_check

            # Execute async checks
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                robots_result, sitemap_result, llms_result = loop.run_until_complete(run_file_checks())
            finally:
                loop.close()

            # Process robots.txt results
            if robots_result.get("exists") and robots_result.get("has_ai_rules"):
                # Check if any bots are blocked
                blocked_count = 0
                for bot, rules in robots_result.get("ai_rules", {}).items():
                    if "/" in rules.get("disallow", []) and "/" not in rules.get("allow", []):
                        blocked_count += 1

                if blocked_count > 0:
                    analysis["scores"]["robots_txt"] = 25  # Blocking AI is bad
                else:
                    analysis["scores"]["robots_txt"] = 100  # Has AI rules and allows
            elif robots_result.get("exists"):
                analysis["scores"]["robots_txt"] = 50  # Has robots.txt but no AI rules
            else:
                analysis["scores"]["robots_txt"] = 0  # No robots.txt

            # Add robots.txt recommendations
            analysis["recommendations"].extend(robots_result.get("recommendations", []))

            # Process sitemap.xml results
            if sitemap_result.get("exists"):
                analysis["scores"]["sitemap"] = 100
            else:
                analysis["scores"]["sitemap"] = 0

            # Add sitemap recommendations
            analysis["recommendations"].extend(sitemap_result.get("recommendations", []))

            # Process llms.txt results
            if llms_result.get("exists") and not llms_result.get("valid", True):
                analysis["scores"]["llms_txt"] = 50  # Exists but invalid
            elif llms_result.get("exists"):
                analysis["scores"]["llms_txt"] = 100
            else:
                analysis["scores"]["llms_txt"] = 0

            # Add llms.txt recommendations (low priority since it's not widely adopted)
            analysis["recommendations"].extend(llms_result.get("recommendations", []))

            # Calculate overall readiness score
            total_score = sum(analysis["scores"].values())
            max_score = len(analysis["scores"]) * 100
            analysis["overall_score"] = round((total_score / max_score) * 100, 2)

            # Determine readiness level
            if analysis["overall_score"] >= 80:
                analysis["readiness_level"] = "excellent"
            elif analysis["overall_score"] >= 60:
                analysis["readiness_level"] = "good"
            elif analysis["overall_score"] >= 40:
                analysis["readiness_level"] = "fair"
            else:
                analysis["readiness_level"] = "poor"

            # Store in database
            ai_readiness = AIReadinessResult(
                product_id=product_id,
                readiness_score=analysis["overall_score"],
                structured_data_score=analysis["scores"].get("structured_data", 0),
                has_structured_data=analysis.get("structured_data", False),
                has_llms_txt=llms_result.get("exists", False),
                llms_txt_content=llms_result.get("content", None) if llms_result.get("exists") else None,
                llms_txt_valid=llms_result.get("valid", True) if llms_result.get("exists") else False,
                has_robots_ai=robots_result.get("has_ai_rules", False),
                robots_ai_rules=robots_result.get("ai_rules", {}) if robots_result.get("has_ai_rules") else None,
                meta_tags=metadata,
                has_description=bool(metadata.get("description")),
                has_og_tags=bool(metadata.get("og:title")),
                has_twitter_cards=bool(metadata.get("twitter:card")),
                content_length=len(text_content.split()),
                score_breakdown=analysis["scores"],
                recommendations=analysis["recommendations"],
                checked_at=datetime.utcnow()
            )
            db.add(ai_readiness)
            db.commit()

            # Generate Recommendation records from analysis
            logger.info(f"Generating {len(analysis['recommendations'])} recommendations for product {product_id}")

            for rec_data in analysis["recommendations"]:
                try:
                    recommendation = Recommendation(
                        product_id=product_id,
                        type="technical",  # Most are technical recommendations
                        category=rec_data.get("category", "general"),
                        priority=rec_data.get("priority", "medium"),
                        title=generate_recommendation_title(rec_data),
                        description=rec_data.get("message", ""),
                        implementation_guide=rec_data.get("implementation", ""),
                        impact_score=calculate_impact_score(rec_data),
                        effort_score=calculate_effort_score(rec_data),
                        status="active",
                        source="ai_analysis",
                        source_details={"analysis_date": datetime.utcnow().isoformat()},
                        created_at=datetime.utcnow(),
                        updated_at=datetime.utcnow()
                    )
                    db.add(recommendation)
                except Exception as e:
                    logger.error(f"Failed to create recommendation: {str(e)}")
                    continue

            db.commit()
            logger.info(f"Successfully generated recommendations for product {product_id}")

            logger.info(f"AI readiness analysis complete for {product.name}: {analysis['readiness_level']} ({analysis['overall_score']}%)")

            return analysis

        except Exception as e:
            logger.error(f"AI readiness analysis failed for product {product_id}: {str(e)}")
            raise


@celery_app.task(bind=True, name="workers.tasks.scraping.monitor_competitor_websites")
def monitor_competitor_websites(
    self,
    organization_id: int
) -> Dict[str, Any]:
    """
    Monitor all competitor websites for an organization.

    Args:
        organization_id: Organization ID

    Returns:
        Monitoring results for all competitors
    """
    db = next(get_db_context())

    try:
        # Get all competitors for organization
        competitors = db.query(Competitor).filter(
            Competitor.organization_id == organization_id,
            Competitor.is_active == True
        ).all()

        if not competitors:
            return {
                "organization_id": organization_id,
                "competitors_monitored": 0,
                "results": []
            }

        results = []

        # Monitor each competitor
        for i, competitor in enumerate(competitors):
            if current_task:
                current_task.update_state(
                    state="PROGRESS",
                    meta={
                        "current": i + 1,
                        "total": len(competitors),
                        "processing": competitor.name
                    }
                )

            if competitor.website_url:
                try:
                    scrape_result = scrape_website.apply_async(
                        args=[competitor.website_url]
                    ).get()

                    results.append({
                        "competitor_id": competitor.id,
                        "name": competitor.name,
                        "url": competitor.website_url,
                        "success": scrape_result.get("success"),
                        "title": scrape_result.get("title"),
                        "error": scrape_result.get("error")
                    })

                except Exception as e:
                    results.append({
                        "competitor_id": competitor.id,
                        "name": competitor.name,
                        "url": competitor.website_url,
                        "success": False,
                        "error": str(e)
                    })

        return {
            "organization_id": organization_id,
            "competitors_monitored": len(competitors),
            "successful": sum(1 for r in results if r.get("success")),
            "failed": sum(1 for r in results if not r.get("success")),
            "results": results,
            "monitored_at": datetime.utcnow().isoformat()
        }

    finally:
        db.close()