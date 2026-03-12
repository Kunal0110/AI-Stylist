"""
Product review scraper with fit feedback extraction
Supports Yotpo and other review platforms
"""

from playwright.sync_api import sync_playwright, Page
from typing import Dict, List, Optional
import json
import re
from bs4 import BeautifulSoup
from fit_extractor import FitKeywordExtractor, FitFeedback


class ReviewScraper:
    """Scrape product reviews with fit feedback"""
    
    def __init__(self):
        self.fit_extractor = FitKeywordExtractor()
        self.playwright = None
        self.browser = None
        self.context = None
    
    def __enter__(self):
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=True)
        self.context = self.browser.new_context(
            user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
        )
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.context:
            self.context.close()
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()
    
    def scrape_product_reviews(
        self, 
        product_url: str,
        max_reviews: int = 50
    ) -> List[Dict]:
        """Scrape reviews from a product page"""
        
        page = self.context.new_page()
        page.goto(product_url, wait_until='networkidle', timeout=30000)
        
        # Wait for reviews to load
        page.wait_for_timeout(3000)
        
        # Detect review platform
        html = page.content()
        soup = BeautifulSoup(html, 'html.parser')
        
        if self._is_yotpo(soup):
            reviews = self._scrape_yotpo_reviews(page, soup, max_reviews)
        elif self._is_judgeme(soup):
            reviews = self._scrape_judgeme_reviews(page, soup, max_reviews)
        elif self._is_stamped(soup):
            reviews = self._scrape_stamped_reviews(page, soup, max_reviews)
        else:
            reviews = self._scrape_generic_reviews(page, soup, max_reviews)
        
        page.close()
        return reviews
    
    def _is_yotpo(self, soup: BeautifulSoup) -> bool:
        """Check if page uses Yot po reviews"""
        return bool(
            soup.find(class_=re.compile('yotpo')) or 
            soup.find(id=re.compile('yotpo'))
        )
    
    def _is_judgeme(self, soup: BeautifulSoup) -> bool:
        """Check if page uses Judge.me reviews"""
        return bool(soup.find(class_=re.compile('jdgm')))
    
    def _is_stamped(self, soup: BeautifulSoup) -> bool:
        """Check if page uses Stamped.io reviews"""
        return bool(soup.find(class_=re.compile('stamped')))
    
    def _scrape_yotpo_reviews(
        self, 
        page: Page, 
        soup: BeautifulSoup,
        max_reviews: int
    ) -> List[Dict]:
        """Scrape Yotpo reviews (used by Everlane and others)"""
        
        reviews = []
        
        # Try to load more reviews if button exists
        try:
            load_more_button = page.query_selector('.yotpo-review-show-more, .yotpo-clr')
            if load_more_button:
                for _ in range(3):  # Click up to 3 times
                    load_more_button.click()
                    page.wait_for_timeout(1000)
        except:
            pass
        
        # Get updated HTML after loading more
        html = page.content()
        soup = BeautifulSoup(html, 'html.parser')
        
        # Find review elements
        review_elements = soup.find_all(class_=re.compile('yotpo-review(?!-show-more)'))
        
        for elem in review_elements[:max_reviews]:
            review = self._parse_yotpo_review(elem)
            if review:
                reviews.append(review)
        
        return reviews
    
    def _parse_yotpo_review(self, elem) -> Optional[Dict]:
        """Parse a single Yotpo review element"""
        
        try:
            # Extract review text
            content_elem = elem.find(class_=re.compile('yotpo-review-wrapper|content-review'))
            if not content_elem:
                return None
            
            review_text = content_elem.get_text(strip=True)
            
            # Extract rating
            rating = 5  # Default
            star_elem = elem.find(class_=re.compile('yotpo-stars'))
            if star_elem:
                filled_stars = star_elem.find_all(class_=re.compile('yotpo-icon-star|filled'))
                rating = len(filled_stars)
            
            # Extract verified purchase
            verified = bool(elem.find(string=re.compile('Verified|verified')))
            
            # Extract helpful count
            helpful_count = 0
            helpful_elem = elem.find(class_=re.compile('vote-sum'))
            if helpful_elem:
                helpful_text = helpful_elem.get_text(strip=True)
                helpful_match = re.search(r'(\d+)', helpful_text)
                if helpful_match:
                    helpful_count = int(helpful_match.group(1))
            
            # Extract fit feedback using our extractor
            fit_feedback = self.fit_extractor.extract(review_text)
            
            # Extract customer profile data (Yotpo specific)
            profile = self._extract_yotpo_profile(elem)
            
            return {
                'review_text': review_text,
                'rating': rating,
                'verified': verified,
                'helpful_count': helpful_count,
                'fit_feedback': fit_feedback,
                'customer_profile': profile,
            }
        
        except Exception as e:
            print(f"Error parsing Yotpo review: {e}")
            return None
    
    def _extract_yotpo_profile(self, elem) -> Dict:
        """Extract customer profile from Yotpo review"""
        
        profile = {}
        
        # Body type
        body_type_elem = elem.find(string=re.compile('Body Type:'))
        if body_type_elem:
            parent = body_type_elem.find_parent()
            if parent:
                profile['body_type'] = parent.get_text(strip=True).replace('Body Type:', '').strip()
        
        # Height
        height_elem = elem.find(string=re.compile('Height:'))
        if height_elem:
            parent = height_elem.find_parent()
            if parent:
                profile['height'] = parent.get_text(strip=True).replace('Height:', '').strip()
        
        # Size purchased
        size_elem = elem.find(class_=re.compile('purchase-size|size-purchased'))
        if size_elem:
            profile['size_purchased'] = size_elem.get_text(strip=True)
        
        return profile
    
    def _scrape_judgeme_reviews(
        self, 
        page: Page, 
        soup: BeautifulSoup,
        max_reviews: int
    ) -> List[Dict]:
        """Scrape Judge.me reviews"""
        
        reviews = []
        review_elements = soup.find_all(class_=re.compile('jdgm-rev(?!-__)'))
        
        for elem in review_elements[:max_reviews]:
            try:
                # Review text
                content = elem.find(class_='jdgm-rev__body')
                if not content:
                    continue
                
                review_text = content.get_text(strip=True)
                
                # Rating
                stars = elem.find_all(class_='jdgm-rev__icon--star')
                rating = len([s for s in stars if 'jdgm--on' in s.get('class', [])])
                
                # Verified
                verified = bool(elem.find(class_='jdgm-rev__badge'))
                
                # Extract fit feedback
                fit_feedback = self.fit_extractor.extract(review_text)
                
                reviews.append({
                    'review_text': review_text,
                    'rating': rating,
                    'verified': verified,
                    'helpful_count': 0,
                    'fit_feedback': fit_feedback,
                    'customer_profile': {},
                })
            
            except Exception as e:
                print(f"Error parsing Judge.me review: {e}")
                continue
        
        return reviews
    
    def _scrape_stamped_reviews(
        self, 
        page: Page, 
        soup: BeautifulSoup,
        max_reviews: int
    ) -> List[Dict]:
        """Scrape Stamped.io reviews"""
        
        reviews = []
        review_elements = soup.find_all(class_=re.compile('stamped-review-'))
        
        for elem in review_elements[:max_reviews]:
            try:
                # Review text
                content = elem.find(class_=re.compile('stamped-review-content-body'))
                if not content:
                    continue
                
                review_text = content.get_text(strip=True)
                
                # Rating
                rating_elem = elem.find(class_=re.compile('stamped-starrating'))
                rating = 5
                if rating_elem and 'data-rating' in rating_elem.attrs:
                    rating = int(float(rating_elem['data-rating']))
                
                # Extract fit feedback
                fit_feedback = self.fit_extractor.extract(review_text)
                
                reviews.append({
                    'review_text': review_text,
                    'rating': rating,
                    'verified': False,
                    'helpful_count': 0,
                    'fit_feedback': fit_feedback,
                    'customer_profile': {},
                })
            
            except Exception as e:
                print(f"Error parsing Stamped review: {e}")
                continue
        
        return reviews
    
    def _scrape_generic_reviews(
        self, 
        page: Page, 
        soup: BeautifulSoup,
        max_reviews: int
    ) -> List[Dict]:
        """Fallback generic review scraper"""
        
        reviews = []
        
        # Look for common review patterns
        review_elements = (
            soup.find_all(class_=re.compile('review(?!-count|rating|score)', re.I)) or
            soup.find_all(attrs={'data-review-id': True}) or
            soup.find_all('article', class_=re.compile('review', re.I))
        )
        
        for elem in review_elements[:max_reviews]:
            # Try to extract text from common patterns
            text_elem = (
                elem.find(class_=re.compile('review[-_]?(?:text|body|content)', re.I)) or
                elem.find('p') or
                elem
            )
            
            if not text_elem:
                continue
            
            review_text = text_elem.get_text(strip=True)
            
            # Skip if too short (likely not a real review)
            if len(review_text) < 20:
                continue
            
            # Extract fit feedback
            fit_feedback = self.fit_extractor.extract(review_text)
            
            reviews.append({
                'review_text': review_text,
                'rating': 5,  # Unknown
                'verified': False,
                'helpful_count': 0,
                'fit_feedback': fit_feedback,
                'customer_profile': {},
            })
        
        return reviews


# Example usage
if __name__ == "__main__":
    print("Testing review scraper...")
    
    # Test with Everlane product
    test_url = "https://www.everlane.com/products/womens-supima-micro-rib-ss-crew-agave-green"
    
    with ReviewScraper() as scraper:
        reviews = scraper.scrape_product_reviews(test_url, max_reviews=5)
        
        print(f"\n✅ Scraped {len(reviews)} reviews\n")
        
        for i, review in enumerate(reviews, 1):
            print(f"{'='*60}")
            print(f"Review {i}:")
            print(f"Rating: {review['rating']}/5")
            print(f"Verified: {review['verified']}")
            print(f"Text: {review['review_text'][:100]}...")
            print(f"\nFit Feedback:")
            fb = review['fit_feedback']
            print(f"  Runs small: {fb.runs_small}")
            print(f"  True to size: {fb.true_to_size}")
            print(f"  Confidence: {fb.confidence:.2f}")
            if fb.extracted_phrases:
                print(f"  Keywords: {fb.extracted_phrases[:3]}")
            print()
