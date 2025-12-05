import asyncio
import time
import base64
import re
from typing import Dict, Any, List, Optional
from browser_use import Agent
from langchain_openai import ChatOpenAI
import logging
from io import BytesIO

logger = logging.getLogger(__name__)

class AIVisibilityChecker:
    """Check brand visibility on AI platforms using Browser Use"""
    
    def __init__(self, platform: str, query_text: str, brand_domain: str, api_key: str):
        self.platform = platform.lower()
        self.query_text = query_text
        self.brand_domain = brand_domain.lower().replace('https://', '').replace('http://', '').split('/')[0]
        self.brand_name = self.extract_brand_name(brand_domain)
        
        # Initialize LLM for Browser Use
        self.llm = ChatOpenAI(
            model="gpt-4o-mini",
            api_key=api_key,
            temperature=0.1
        )
        
        self.results = {
            'platform': platform,
            'query_text': query_text,
            'raw_response': '',
            'response_screenshot': None,
            'mentions': [],
            'processing_time_ms': 0
        }
    
    def extract_brand_name(self, domain: str) -> str:
        """Extract brand name from domain"""
        # Remove common TLDs and www
        name = domain.replace('www.', '')
        name = re.sub(r'\.(com|org|net|io|co|ai|app|dev|tech)$', '', name)
        # Capitalize first letter
        return name.capitalize()
    
    async def check(self) -> Dict[str, Any]:
        """Run visibility check on the platform"""
        start_time = time.time()
        
        try:
            # Map platform to URL
            platform_urls = {
                'perplexity': 'https://www.perplexity.ai',
                'chatgpt': 'https://chat.openai.com',
                'claude': 'https://claude.ai',
                'gemini': 'https://gemini.google.com'
            }
            
            if self.platform not in platform_urls:
                raise ValueError(f"Unsupported platform: {self.platform}")
            
            platform_url = platform_urls[self.platform]
            
            # Create agent with specific task
            agent = Agent(
                task=self._create_task(platform_url),
                llm=self.llm,
                max_steps=15,
                timeout=60
            )
            
            # Run the agent
            logger.info(f"Starting visibility check on {self.platform} for query: {self.query_text}")
            result = await agent.run()
            
            # Process the result
            self._process_agent_result(result)
            
        except Exception as e:
            logger.error(f"Error checking visibility on {self.platform}: {str(e)}")
            self.results['raw_response'] = f"Error: {str(e)}"
        
        finally:
            self.results['processing_time_ms'] = int((time.time() - start_time) * 1000)
        
        return self.results
    
    def _create_task(self, platform_url: str) -> str:
        """Create task instructions for the agent"""
        if self.platform == 'perplexity':
            return f"""
            1. Navigate to {platform_url}
            2. Find the search input field
            3. Type the query: "{self.query_text}"
            4. Submit the search
            5. Wait for the response to load completely
            6. Extract the entire response text
            7. Take a screenshot of the response
            8. Return the complete response text and note any brand mentions
            """
        
        elif self.platform == 'chatgpt':
            return f"""
            1. Navigate to {platform_url}
            2. If there's a login screen, click "Continue without signing in" or similar
            3. Find the chat input field
            4. Type the query: "{self.query_text}"
            5. Submit the message
            6. Wait for ChatGPT to finish responding
            7. Extract the entire response
            8. Take a screenshot
            9. Return the complete response text
            """
        
        elif self.platform == 'claude':
            return f"""
            1. Navigate to {platform_url}
            2. If there's a welcome screen, proceed to chat
            3. Find the message input field
            4. Type the query: "{self.query_text}"
            5. Send the message
            6. Wait for Claude to finish responding
            7. Extract the complete response
            8. Take a screenshot
            9. Return the full response text
            """
        
        else:  # Gemini
            return f"""
            1. Navigate to {platform_url}
            2. Find the prompt input field
            3. Type the query: "{self.query_text}"
            4. Submit the prompt
            5. Wait for Gemini to complete its response
            6. Extract the entire response
            7. Take a screenshot
            8. Return the complete response text
            """
    
    def _process_agent_result(self, result: Any):
        """Process the result from Browser Use agent"""
        # Extract response text
        if hasattr(result, 'text'):
            self.results['raw_response'] = str(result.text)
        elif isinstance(result, dict) and 'response' in result:
            self.results['raw_response'] = result['response']
        elif isinstance(result, str):
            self.results['raw_response'] = result
        else:
            self.results['raw_response'] = str(result)
        
        # Extract screenshot if available
        if hasattr(result, 'screenshot'):
            try:
                # Convert screenshot to base64
                if isinstance(result.screenshot, bytes):
                    self.results['response_screenshot'] = base64.b64encode(result.screenshot).decode('utf-8')
                elif isinstance(result.screenshot, str):
                    self.results['response_screenshot'] = result.screenshot
            except Exception as e:
                logger.error(f"Error processing screenshot: {str(e)}")
        
        # Parse mentions from the response
        self._parse_mentions()
    
    def _parse_mentions(self):
        """Parse brand mentions from the raw response"""
        response_text = self.results['raw_response'].lower()
        
        # Find all brand mentions
        brands_found = set()
        
        # Check for our brand
        our_brand_mentioned = False
        our_brand_contexts = []
        
        # Different variations to check
        brand_variations = [
            self.brand_domain,
            self.brand_name.lower(),
            self.brand_domain.replace('.com', ''),
            self.brand_domain.replace('.io', ''),
        ]
        
        for variation in brand_variations:
            if variation in response_text:
                our_brand_mentioned = True
                # Extract context around mention
                contexts = self._extract_contexts(response_text, variation)
                our_brand_contexts.extend(contexts)
        
        if our_brand_mentioned:
            # Create mention entry for our brand
            mention = {
                'brand_name': self.brand_name,
                'is_our_brand': True,
                'contexts': our_brand_contexts,
                'sentiment': self._analyze_sentiment(our_brand_contexts),
                'position': self._find_position(response_text, self.brand_name.lower()),
                'prominence_score': self._calculate_prominence(response_text, self.brand_name.lower())
            }
            self.results['mentions'].append(mention)
        
        # Find competitor mentions (common SaaS brands for now)
        competitors = self._find_competitors(response_text)
        
        for competitor in competitors:
            if competitor != self.brand_name.lower():
                contexts = self._extract_contexts(response_text, competitor)
                mention = {
                    'brand_name': competitor.capitalize(),
                    'is_our_brand': False,
                    'contexts': contexts,
                    'sentiment': self._analyze_sentiment(contexts),
                    'position': self._find_position(response_text, competitor),
                    'prominence_score': self._calculate_prominence(response_text, competitor)
                }
                self.results['mentions'].append(mention)
    
    def _extract_contexts(self, text: str, keyword: str, window: int = 100) -> List[str]:
        """Extract context windows around keyword mentions"""
        contexts = []
        text_lower = text.lower()
        keyword_lower = keyword.lower()
        
        # Find all occurrences
        start = 0
        while True:
            pos = text_lower.find(keyword_lower, start)
            if pos == -1:
                break
            
            # Extract context window
            context_start = max(0, pos - window)
            context_end = min(len(text), pos + len(keyword) + window)
            context = text[context_start:context_end]
            
            # Clean up context
            context = context.strip()
            if context:
                contexts.append(context)
            
            start = pos + 1
        
        return contexts
    
    def _analyze_sentiment(self, contexts: List[str]) -> str:
        """Analyze sentiment from contexts"""
        if not contexts:
            return 'neutral'
        
        positive_words = ['best', 'excellent', 'great', 'recommended', 'top', 'leading', 'popular', 'powerful']
        negative_words = ['worst', 'bad', 'poor', 'avoid', 'problem', 'issue', 'difficult', 'complex']
        
        positive_count = 0
        negative_count = 0
        
        for context in contexts:
            context_lower = context.lower()
            positive_count += sum(1 for word in positive_words if word in context_lower)
            negative_count += sum(1 for word in negative_words if word in context_lower)
        
        if positive_count > negative_count * 1.5:
            return 'positive'
        elif negative_count > positive_count * 1.5:
            return 'negative'
        elif positive_count > 0 and negative_count > 0:
            return 'mixed'
        else:
            return 'neutral'
    
    def _find_position(self, text: str, brand: str) -> int:
        """Find the position of brand mention (1st, 2nd, etc.)"""
        # Split response into sentences or list items
        lines = text.split('\n')
        position = 0
        
        for i, line in enumerate(lines):
            if brand in line.lower():
                # Check if this looks like a numbered list
                if re.match(r'^\d+[\.\)]\s', line.strip()):
                    match = re.match(r'^(\d+)', line.strip())
                    if match:
                        return int(match.group(1))
                else:
                    # Count which mention this is
                    position += 1
                    if position == 1:
                        return 1
        
        return position if position > 0 else None
    
    def _calculate_prominence(self, text: str, brand: str) -> float:
        """Calculate prominence score (0-1) based on position and frequency"""
        if brand not in text.lower():
            return 0.0
        
        text_lower = text.lower()
        
        # Factors for prominence
        score = 0.0
        
        # Check if mentioned in first 200 characters
        if brand in text_lower[:200]:
            score += 0.3
        
        # Check frequency
        count = text_lower.count(brand)
        score += min(0.3, count * 0.1)
        
        # Check if in a heading or emphasized text
        if f"**{brand}" in text_lower or f"# {brand}" in text_lower:
            score += 0.2
        
        # Check if it's the first brand mentioned
        brands = self._find_all_brands(text_lower)
        if brands and brands[0] == brand:
            score += 0.2
        
        return min(1.0, score)
    
    def _find_competitors(self, text: str) -> List[str]:
        """Find competitor brand mentions in text"""
        # Common competitors (this would be expanded based on the brand's industry)
        common_competitors = [
            'notion', 'airtable', 'monday', 'asana', 'trello', 'clickup',
            'slack', 'teams', 'discord', 'zoom',
            'salesforce', 'hubspot', 'pipedrive', 'zoho',
            'stripe', 'paypal', 'square', 'shopify',
            'mailchimp', 'sendinblue', 'convertkit',
            'canva', 'figma', 'adobe', 'sketch'
        ]
        
        found = []
        text_lower = text.lower()
        
        for competitor in common_competitors:
            if competitor in text_lower and competitor != self.brand_name.lower():
                found.append(competitor)
        
        return found
    
    def _find_all_brands(self, text: str) -> List[str]:
        """Find all brand names in order of appearance"""
        brands = []
        # This would be more sophisticated in production
        words = text.split()
        
        for word in words:
            # Simple heuristic: capitalized words that look like brands
            if word and word[0].isupper() and len(word) > 2:
                clean_word = re.sub(r'[^\w]', '', word).lower()
                if clean_word and clean_word not in brands:
                    brands.append(clean_word)
        
        return brands