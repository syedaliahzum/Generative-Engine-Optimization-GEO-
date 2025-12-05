import asyncio
from playwright.async_api import async_playwright
from typing import Dict, Any, Optional, List
import json
import re
from urllib.parse import urlparse
import logging

logger = logging.getLogger(__name__)

class AIReadinessChecker:
    """Check website AI readiness and optimization"""
    
    def __init__(self, domain: str):
        self.domain = domain.lower().strip()
        self.base_url = f"https://{self.domain}" if not self.domain.startswith('http') else self.domain
        self.results = {
            'has_llms_txt': False,
            'llms_txt_content': None,
            'has_robots_ai': False,
            'robots_ai_rules': {},
            'has_structured_data': False,
            'structured_data_types': [],
            'ai_meta_tags': {},
            'readiness_score': 0.0,
            'recommendations': []
        }
    
    async def check_all(self) -> Dict[str, Any]:
        """Run all AI readiness checks"""
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent='Mozilla/5.0 (compatible; RankingAI/1.0; +https://rankingai.com/bot)'
            )
            page = await context.new_page()
            
            try:
                # Check for AI instruction files
                await self.check_llms_txt(page)
                await self.check_robots_txt(page)
                
                # Check main page for structured data
                await self.check_structured_data(page)
                await self.check_ai_meta_tags(page)
                
                # Calculate readiness score
                self.calculate_score()
                
                # Generate recommendations
                self.generate_recommendations()
                
            except Exception as e:
                logger.error(f"Error checking {self.domain}: {str(e)}")
                self.results['recommendations'].append(f"Error accessing website: {str(e)}")
            
            finally:
                await browser.close()
        
        return self.results
    
    async def check_llms_txt(self, page):
        """Check for .well-known/llms.txt file"""
        url = f"{self.base_url}/.well-known/llms.txt"
        
        try:
            response = await page.goto(url, wait_until='networkidle', timeout=10000)
            
            if response and response.status == 200:
                content = await page.content()
                # Extract text content from HTML
                text_content = await page.evaluate('() => document.body.innerText')
                
                self.results['has_llms_txt'] = True
                self.results['llms_txt_content'] = text_content[:5000] if text_content else None
                logger.info(f"Found llms.txt for {self.domain}")
        except Exception as e:
            logger.debug(f"No llms.txt found for {self.domain}: {str(e)}")
    
    async def check_robots_txt(self, page):
        """Check robots.txt for AI bot directives"""
        url = f"{self.base_url}/robots.txt"
        
        try:
            response = await page.goto(url, wait_until='networkidle', timeout=10000)
            
            if response and response.status == 200:
                content = await page.evaluate('() => document.body.innerText')
                
                if content:
                    # Parse for AI-specific user agents
                    ai_bots = ['GPTBot', 'ChatGPT', 'Claude-Web', 'PerplexityBot', 'Bard', 'BingBot']
                    ai_rules = {}
                    
                    lines = content.split('\n')
                    current_agent = None
                    
                    for line in lines:
                        line = line.strip()
                        
                        if line.startswith('User-agent:'):
                            agent = line.split(':', 1)[1].strip()
                            if any(bot.lower() in agent.lower() for bot in ai_bots):
                                current_agent = agent
                                ai_rules[agent] = {'allow': [], 'disallow': []}
                        
                        elif current_agent and line.startswith('Allow:'):
                            path = line.split(':', 1)[1].strip()
                            ai_rules[current_agent]['allow'].append(path)
                        
                        elif current_agent and line.startswith('Disallow:'):
                            path = line.split(':', 1)[1].strip()
                            ai_rules[current_agent]['disallow'].append(path)
                    
                    if ai_rules:
                        self.results['has_robots_ai'] = True
                        self.results['robots_ai_rules'] = ai_rules
                        logger.info(f"Found AI bot rules in robots.txt for {self.domain}")
        
        except Exception as e:
            logger.debug(f"Error checking robots.txt for {self.domain}: {str(e)}")
    
    async def check_structured_data(self, page):
        """Check for structured data (JSON-LD, Schema.org)"""
        try:
            # Navigate to main page
            response = await page.goto(self.base_url, wait_until='networkidle', timeout=15000)
            
            if response and response.status == 200:
                # Check for JSON-LD
                json_ld_scripts = await page.query_selector_all('script[type="application/ld+json"]')
                
                if json_ld_scripts:
                    self.results['has_structured_data'] = True
                    self.results['structured_data_types'].append('json-ld')
                    
                    # Try to parse and identify schema types
                    for script in json_ld_scripts[:3]:  # Check first 3
                        try:
                            content = await script.inner_text()
                            data = json.loads(content)
                            
                            if '@type' in data:
                                schema_type = data['@type']
                                if schema_type not in self.results['structured_data_types']:
                                    self.results['structured_data_types'].append(f"schema:{schema_type}")
                        except:
                            pass
                
                # Check for OpenGraph tags
                og_tags = await page.query_selector_all('meta[property^="og:"]')
                if og_tags:
                    self.results['has_structured_data'] = True
                    if 'opengraph' not in self.results['structured_data_types']:
                        self.results['structured_data_types'].append('opengraph')
                
                # Check for Twitter Card tags
                twitter_tags = await page.query_selector_all('meta[name^="twitter:"]')
                if twitter_tags:
                    self.results['has_structured_data'] = True
                    if 'twitter-card' not in self.results['structured_data_types']:
                        self.results['structured_data_types'].append('twitter-card')
        
        except Exception as e:
            logger.error(f"Error checking structured data for {self.domain}: {str(e)}")
    
    async def check_ai_meta_tags(self, page):
        """Check for AI-specific meta tags"""
        try:
            if page.url.startswith(self.base_url):
                # Check for various AI-related meta tags
                meta_selectors = [
                    'meta[name="ai-description"]',
                    'meta[name="llm-description"]',
                    'meta[name="chatbot-description"]',
                    'meta[property="ai:description"]',
                    'meta[name="description"]'  # Regular description as fallback
                ]
                
                for selector in meta_selectors:
                    tags = await page.query_selector_all(selector)
                    
                    for tag in tags:
                        name = await tag.get_attribute('name') or await tag.get_attribute('property')
                        content = await tag.get_attribute('content')
                        
                        if name and content:
                            self.results['ai_meta_tags'][name] = content[:500]
        
        except Exception as e:
            logger.debug(f"Error checking AI meta tags for {self.domain}: {str(e)}")
    
    def calculate_score(self):
        """Calculate overall AI readiness score (0-100)"""
        score = 0
        
        # llms.txt file (30 points)
        if self.results['has_llms_txt']:
            score += 30
        
        # AI bot rules in robots.txt (20 points)
        if self.results['has_robots_ai']:
            score += 20
            # Bonus for allowing AI bots
            if self.results['robots_ai_rules']:
                allows_any = any(
                    rules.get('allow', []) for rules in self.results['robots_ai_rules'].values()
                )
                if allows_any:
                    score += 5
        
        # Structured data (25 points)
        if self.results['has_structured_data']:
            score += 15
            # Bonus for multiple types
            if len(self.results['structured_data_types']) >= 2:
                score += 10
        
        # AI meta tags (20 points)
        if self.results['ai_meta_tags']:
            score += 10
            # Bonus for AI-specific tags
            ai_specific = any(
                'ai' in key.lower() or 'llm' in key.lower() 
                for key in self.results['ai_meta_tags'].keys()
            )
            if ai_specific:
                score += 10
        
        self.results['readiness_score'] = min(score, 100)
    
    def generate_recommendations(self):
        """Generate actionable recommendations"""
        recommendations = []
        
        if not self.results['has_llms_txt']:
            recommendations.append(
                "Add a .well-known/llms.txt file to provide instructions for AI crawlers"
            )
        
        if not self.results['has_robots_ai']:
            recommendations.append(
                "Add AI bot directives to robots.txt (GPTBot, ChatGPT-User, PerplexityBot)"
            )
        elif self.results['robots_ai_rules']:
            # Check if any AI bots are blocked
            for bot, rules in self.results['robots_ai_rules'].items():
                if rules.get('disallow', []) and not rules.get('allow', []):
                    recommendations.append(f"Consider allowing {bot} access to improve AI visibility")
        
        if not self.results['has_structured_data']:
            recommendations.append(
                "Implement structured data (JSON-LD) to help AI understand your content"
            )
        elif 'json-ld' not in self.results['structured_data_types']:
            recommendations.append(
                "Add JSON-LD structured data for better AI comprehension"
            )
        
        if not self.results['ai_meta_tags']:
            recommendations.append(
                "Add descriptive meta tags to help AI systems understand your brand"
            )
        elif not any('ai' in k.lower() for k in self.results['ai_meta_tags'].keys()):
            recommendations.append(
                "Consider adding AI-specific meta tags (ai-description, llm-description)"
            )
        
        # Score-based recommendations
        if self.results['readiness_score'] < 30:
            recommendations.insert(0, "CRITICAL: Your site has minimal AI optimization")
        elif self.results['readiness_score'] < 60:
            recommendations.insert(0, "Your site needs improvement for AI visibility")
        elif self.results['readiness_score'] >= 80:
            recommendations.insert(0, "Good AI optimization! Consider minor improvements")
        
        self.results['recommendations'] = recommendations