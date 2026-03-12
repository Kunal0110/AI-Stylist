"""
Brand-specific size chart scraper
Handles different size chart formats for each brand
"""

from playwright.sync_api import sync_playwright
from typing import Dict, List, Optional
import re
from bs4 import BeautifulSoup

class SizeChartScraper:
    """Scrape and parse size charts from brand pages"""
    
    # Brand-specific size chart URLs
    BRAND_URLS = {
        'everlane': {
            'url': 'https://support.everlane.com/hc/en-us/articles/115015904207-What-size-am-I-',
            'categories': ['womens-tops', 'womens-bottoms', 'mens-tops', 'mens-bottoms', 'shoes'],
        },
        'allbirds': {
            'url': 'https://www.allbirds.com/pages/fit-guide',
            'categories': ['mens-shoes', 'womens-shoes'],
        },
        'outdoor_voices': {
            'url': 'https://www.outdoorvoices.com/pages/size-guide',
            'categories': ['womens-activewear', 'mens-activewear'],
        },
        'marine_layer': {
            'url': 'https://www.marinelayer.com/pages/size-charts',
            'categories': ['mens-tops', 'mens-bottoms', 'womens-tops', 'womens-bottoms'],
        },
        'girlfriend_collective': {
            'url': 'https://girlfriend.com/pages/size-guide',
            'categories': ['activewear-tops', 'activewear-bottoms', 'bras'],
        },
        'richer_poorer': {
            'url': 'https://www.richer-poorer.com/pages/size-guide',
            'categories': ['mens-tops', 'mens-bottoms', 'womens-tops', 'womens-bottoms', 'underwear'],
        },
        'taylor_stitch': {
            'url': 'https://www.taylorstitch.com/pages/size-guide',
            'categories': ['mens-tops', 'mens-bottoms', 'mens-outerwear'],
        },
        'pistol_lake': {
            'url': 'https://www.pistollake.com/pages/size-guide',
            'categories': ['mens-tops', 'mens-bottoms'],
        },
    }
    
    def __init__(self):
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
    
    def scrape_brand(self, brand_name: str) -> List[Dict]:
        """Scrape all size charts for a brand"""
        
        if brand_name not in self.BRAND_URLS:
            raise ValueError(f"Unknown brand: {brand_name}")
        
        brand_info = self.BRAND_URLS[brand_name]
        page = self.context.new_page()
        page.goto(brand_info['url'], wait_until='networkidle', timeout=30000)
        
        # Wait for content to load
        page.wait_for_timeout(2000)
        
        # Get page HTML
        html = page.content()
        soup = BeautifulSoup(html, 'html.parser')
        
        # Brand-specific parsing
        if brand_name == 'everlane':
            charts = self._parse_everlane(soup, brand_info['url'])
        elif brand_name == 'allbirds':
            charts = self._parse_allbirds(soup, brand_info['url'])
        elif brand_name == 'outdoor_voices':
            charts = self._parse_outdoor_voices(soup, brand_info['url'])
        elif brand_name == 'marine_layer':
            charts = self._parse_marine_layer(soup, brand_info['url'])
        elif brand_name == 'girlfriend_collective':
            charts = self._parse_girlfriend(soup, brand_info['url'])
        elif brand_name == 'richer_poorer':
            charts = self._parse_richer_poorer(soup, brand_info['url'])
        elif brand_name == 'taylor_stitch':
            charts = self._parse_taylor_stitch(soup, brand_info['url'])
        elif brand_name == 'pistol_lake':
            charts = self._parse_pistol_lake(soup, brand_info['url'])
        else:
            charts = self._parse_generic(soup, brand_info['url'])
        
        page.close()
        return charts
    
    def _parse_table(self, table) -> Dict:
        """Generic table parser"""
        
        headers = []
        rows = []
        
        # Get headers
        header_row = table.find('thead') or table.find('tr')
        if header_row:
            headers = [th.get_text(strip=True) for th in header_row.find_all(['th', 'td'])]
        
        # Get data rows
        tbody = table.find('tbody') or table
        for row in tbody.find_all('tr')[1:]:  # Skip header row
            cells = [td.get_text(strip=True) for td in row.find_all(['td', 'th'])]
            if cells:
                rows.append(cells)
        
        return {'headers': headers, 'rows': rows}
    
    def _inches_to_cm(self, measurement: str) -> Optional[float]:
        """Convert inches measurement to cm"""
        
        # Match patterns like "34-36", "34.5", "34 1/2"
        match = re.search(r'(\d+(?:\.\d+)?(?:\s*-\s*\d+(?:\.\d+)?)?)', measurement)
        if not match:
            return None
        
        value_str = match.group(1)
        
        # Handle ranges (take midpoint)
        if '-' in value_str:
            start, end = value_str.split('-')
            value = (float(start) + float(end)) / 2
        else:
            value = float(value_str)
        
        return round(value * 2.54, 2)  # Convert to cm
    
    def _normalize_size_data(self, table_data: Dict, category: str) -> Dict:
        """Convert parsed table to normalized size_data format"""
        
        size_data = {}
        headers = table_data['headers']
        
        # Find size column (usually first)
        size_col_idx = 0
        for i, h in enumerate(headers):
            if any(kw in h.lower() for kw in ['size', 'alpha', 'us']):
                size_col_idx = i
                break
        
        # Map columns to measurement types
        measurement_map = {
            'chest': ['chest', 'bust'],
            'waist': ['waist'],
            'hip': ['hip', 'hips'],
            'inseam': ['inseam', 'leg'],
            'length': ['length', 'garment length'],
            'shoulder': ['shoulder', 'across shoulder'],
            'sleeve': ['sleeve', 'arm length'],
            'neck': ['neck'],
        }
        
        for row in table_data['rows']:
            if len(row) <= size_col_idx:
                continue
            
            size = row[size_col_idx].upper()
            measurements = {}
            
            for i, cell in enumerate(row):
                if i == size_col_idx:
                    continue
                
                header = headers[i].lower() if i < len(headers) else ''
                
                # Match header to measurement type
                for mtype, keywords in measurement_map.items():
                    if any(kw in header for kw in keywords):
                        cm_value = self._inches_to_cm(cell)
                        if cm_value:
                            measurements[f'{mtype}_cm'] = cm_value
                        break
            
            if measurements:
                size_data[size] = measurements
        
        return size_data
    
    def _parse_everlane(self, soup: BeautifulSoup, url: str) -> List[Dict]:
        """Parse Everlane size charts"""
        
        charts = []
        tables = soup.find_all('table')
        
        # Everlane typically has sections for Women's/Men's with multiple categories
        current_section = None
        
        for table in tables:
            # Try to find section heading
            heading = table.find_previous(['h2', 'h3', 'h4'])
            if heading:
                section_text = heading.get_text(strip=True).lower()
                
                # Determine gender and category
                gender = 'Women' if 'women' in section_text else 'Men'
                
                if 'top' in section_text or 'shirt' in section_text:
                    category = 'Tops'
                elif 'bottom' in section_text or 'pant' in section_text or 'jean' in section_text:
                    category = 'Bottoms'
                elif 'shoe' in section_text:
                    category = 'Shoes'
                else:
                    category = 'General'
                
                table_data = self._parse_table(table)
                size_data = self._normalize_size_data(table_data, category.lower())
                
                if size_data:
                    charts.append({
                        'brand': 'Everlane',
                        'category': category,
                        'gender': gender,
                        'region': 'US',
                        'size_data': size_data,
                        'source_url': url,
                        'confidence_score': 1.0,
                    })
        
        return charts
    
    def _parse_allbirds(self, soup: BeautifulSoup, url: str) -> List[Dict]:
        """Parse Allbirds size charts (primarily shoes)"""
        
        charts = []
        tables = soup.find_all('table')
        
        for table in tables:
            heading = table.find_previous(['h2', 'h3'])
            gender = 'Men' if heading and 'men' in heading.get_text().lower() else 'Women'
            
            table_data = self._parse_table(table)
            size_data = self._normalize_size_data(table_data, 'shoes')
            
            if size_data:
                charts.append({
                    'brand': 'Allbirds',
                    'category': 'Shoes',
                    'gender': gender,
                    'region': 'US',
                    'size_data': size_data,
                    'source_url': url,
                    'confidence_score': 1.0,
                })
        
        return charts
    
    def _parse_outdoor_voices(self, soup: BeautifulSoup, url: str) -> List[Dict]:
        """Parse Outdoor Voices activewear size charts"""
        return self._parse_generic(soup, url, brand='Outdoor Voices')
    
    def _parse_marine_layer(self, soup: BeautifulSoup, url: str) -> List[Dict]:
        """Parse Marine Layer size charts"""
        return self._parse_generic(soup, url, brand='Marine Layer')
    
    def _parse_girlfriend(self, soup: BeautifulSoup, url: str) -> List[Dict]:
        """Parse Girlfriend Collective size charts"""
        return self._parse_generic(soup, url, brand='Girlfriend Collective')
    
    def _parse_richer_poorer(self, soup: BeautifulSoup, url: str) -> List[Dict]:
        """Parse Richer Poorer size charts"""
        return self._parse_generic(soup, url, brand='Richer Poorer')
    
    def _parse_taylor_stitch(self, soup: BeautifulSoup, url: str) -> List[Dict]:
        """Parse Taylor Stitch size charts"""
        return self._parse_generic(soup, url, brand='Taylor Stitch')
    
    def _parse_pistol_lake(self, soup: BeautifulSoup, url: str) -> List[Dict]:
        """Parse Pistol Lake size charts"""
        return self._parse_generic(soup, url, brand='Pistol Lake')
    
    def _parse_generic(self, soup: BeautifulSoup, url: str, brand: str = 'Unknown') -> List[Dict]:
        """Generic fallback parser"""
        
        charts = []
        tables = soup.find_all('table')
        
        for table in tables:
            heading = table.find_previous(['h2', 'h3', 'h4'])
            section_text = heading.get_text(strip=True).lower() if heading else ''
            
            gender = 'Women' if 'women' in section_text else 'Men'
            category = 'General'
            
            if 'top' in section_text:
                category = 'Tops'
            elif 'bottom' in section_text or 'pant' in section_text:
                category = 'Bottoms'
            elif 'shoe' in section_text:
                category = 'Shoes'
            
            table_data = self._parse_table(table)
            size_data = self._normalize_size_data(table_data, category.lower())
            
            if size_data:
                charts.append({
                    'brand': brand,
                    'category': category,
                    'gender': gender,
                    'region': 'US',
                    'size_data': size_data,
                    'source_url': url,
                    'confidence_score': 0.9,  # Lower for generic parser
                })
        
        return charts


# Example usage
if __name__ == "__main__":
    print("Testing size chart scraper...")
    
    with SizeChartScraper() as scraper:
        # Test with Everlane
        charts = scraper.scrape_brand('everlane')
        
        print(f"\n✅ Found {len(charts)} size charts for Everlane\n")
        
        for chart in charts:
            print(f"{'='*60}")
            print(f"Brand: {chart['brand']}")
            print(f"Category: {chart['category']}")
            print(f"Gender: {chart['gender']}")
            print(f"Sizes: {list(chart['size_data'].keys())}")
            print(f"Sample (Size M): {chart['size_data'].get('M', 'N/A')}")
