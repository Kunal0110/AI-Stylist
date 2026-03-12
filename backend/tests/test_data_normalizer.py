"""
Tests for Data Normalizer

Run with: pytest tests/test_data_normalizer.py -v
"""

import pytest
from decimal import Decimal
from worker.data_normalizer import DataNormalizer, normalize_title, normalize_color, extract_price


@pytest.fixture
def normalizer():
    """Create a DataNormalizer instance for testing"""
    return DataNormalizer()


class TestTitleNormalization:
    """Tests for title normalization"""
    
    def test_remove_new_keyword(self, normalizer):
        assert normalizer.normalize_title("NEW Men's Jeans") == "Men's Jeans"
        assert normalizer.normalize_title("New Women's Dress") == "Women's Dress"
    
    def test_remove_sale_keyword(self, normalizer):
        assert normalizer.normalize_title("Men's Shirt (SALE)") == "Men's Shirt"
        assert normalizer.normalize_title("Women's Blouse - On Sale") == "Women's Blouse"
    
    def test_remove_fit_descriptors(self, normalizer):
        assert normalizer.normalize_title("Men's Slim Fit Jeans") == "Men's Jeans"
        assert normalizer.normalize_title("Classic Fit Button Down") == "Button Down"
        assert normalizer.normalize_title("Women's Relaxed Fit Tee") == "Women's Tee"
    
    def test_remove_color_suffix(self, normalizer):
        result = normalizer.normalize_title("Men's Jeans - Midnight Blue")
        assert "Men's Jeans" in result
        assert "Midnight" not in result
    
    def test_remove_parentheses(self, normalizer):
        assert normalizer.normalize_title("T-Shirt (Cotton Blend)") == "T-Shirt"
    
    def test_capitalize_properly(self, normalizer):
        assert normalizer.normalize_title("men's cotton t-shirt") == "Men's Cotton T-Shirt"
    
    def test_complex_example(self, normalizer):
        input_title = "NEW Men's Slim Fit Jeans - Midnight (Sale)"
        result = normalizer.normalize_title(input_title)
        assert "Men's Jeans" in result
        assert "NEW" not in result.upper()
        assert "Slim Fit" not in result
        assert "Sale" not in result
    
    def test_empty_string(self, normalizer):
        assert normalizer.normalize_title("") == ""
        assert normalizer.normalize_title(None) == ""


class TestColorNormalization:
    """Tests for color normalization"""
    
    def test_midnight_to_blue(self, normalizer):
        assert normalizer.normalize_color("Midnight") == "blue"
        assert normalizer.normalize_color("midnight") == "blue"
    
    def test_ivory_to_white(self, normalizer):
        assert normalizer.normalize_color("Ivory") == "white"
        assert normalizer.normalize_color("Cream") == "white"
    
    def test_charcoal_to_gray(self, normalizer):
        assert normalizer.normalize_color("Charcoal") == "gray"
        assert normalizer.normalize_color("Slate") == "gray"
    
    def test_standard_colors_unchanged(self, normalizer):
        assert normalizer.normalize_color("Black") == "black"
        assert normalizer.normalize_color("White") == "white"
        assert normalizer.normalize_color("Blue") == "blue"
    
    def test_multicolor_detection(self, normalizer):
        assert normalizer.normalize_color("Black/White") == "multicolor"
        assert normalizer.normalize_color("Multi-colored") == "multicolor"
        assert normalizer.normalize_color("Floral Print") == "multicolor"
    
    def test_empty_color(self, normalizer):
        assert normalizer.normalize_color("") == "unknown"
        assert normalizer.normalize_color(None) == "unknown"
    
    def test_partial_match(self, normalizer):
        assert normalizer.normalize_color("Midnight Blue") == "blue"
        assert normalizer.normalize_color("Charcoal Gray") == "gray"


class TestPriceExtraction:
    """Tests for price extraction"""
    
    def test_structured_price(self, normalizer):
        raw_data = {"price": 49.99, "currency": "USD"}
        price, currency = normalizer.extract_price(raw_data)
        assert price == Decimal("49.99")
        assert currency == "USD"
    
    def test_string_price_usd(self, normalizer):
        price, currency = normalizer.extract_price("$49.99")
        assert price == Decimal("49.99")
        assert currency == "USD"
    
    def test_string_price_eur(self, normalizer):
        price, currency = normalizer.extract_price("€45.00")
        assert price == Decimal("45.00")
        assert currency == "EUR"
    
    def test_string_price_gbp(self, normalizer):
        price, currency = normalizer.extract_price("£39.99")
        assert price == Decimal("39.99")
        assert currency == "GBP"
    
    def test_offers_structure(self, normalizer):
        raw_data = {
            "offers": {
                "price": "89.50",
                "priceCurrency": "USD"
            }
        }
        price, currency = normalizer.extract_price(raw_data)
        assert price == Decimal("89.50")
        assert currency == "USD"
    
    def test_invalid_price(self, normalizer):
        price, currency = normalizer.extract_price("Not a price")
        assert price is None
        assert currency == "USD"  # Default
    
    def test_missing_price(self, normalizer):
        price, currency = normalizer.extract_price({})
        assert price is None
        assert currency == "USD"


class TestFullNormalization:
    """Integration tests for full product normalization"""
    
    def test_normalize_complete_product(self, normalizer):
        product_source = {
            'raw_data': {
                'name': "NEW Men's Slim Fit Chinos - Midnight",
                'color': 'Midnight Blue',
                'price': 79.99,
                'currency': 'USD'
            }
        }
        
        result = normalizer.normalize_product(product_source)
        
        assert "Men's Chinos" in result['normalized_title']
        assert result['normalized_color'] == 'blue'
        assert result['normalized_price'] == Decimal('79.99')
        assert result['normalized_currency'] == 'USD'
    
    def test_normalize_with_offers(self, normalizer):
        product_source = {
            'raw_data': {
                'title': "Women's Cotton T-Shirt (SALE)",
                'colour': 'Ivory',
                'offers': {
                    'price': '29.50',
                    'priceCurrency': 'EUR'
                }
            }
        }
        
        result = normalizer.normalize_product(product_source)
        
        assert result['normalized_title'] == "Women's Cotton T-Shirt"
        assert result['normalized_color'] == 'white'
        assert result['normalized_price'] == Decimal('29.50')
        assert result['normalized_currency'] == 'EUR'


class TestConvenienceFunctions:
    """Test the standalone convenience functions"""
    
    def test_normalize_title_function(self):
        assert normalize_title("NEW Men's Jeans") == "Men's Jeans"
    
    def test_normalize_color_function(self):
        assert normalize_color("Midnight") == "blue"
    
    def test_extract_price_function(self):
        price, currency = extract_price({"price": 49.99})
        assert price == Decimal("49.99")
        assert currency == "USD"
