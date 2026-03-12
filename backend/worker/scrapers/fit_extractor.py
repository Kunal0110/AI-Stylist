"""
Comprehensive Fit Keyword Extractor
Analyzes review text to extract structured fit information
"""

import re
from typing import Dict, List, Optional
from dataclasses import dataclass

@dataclass
class FitFeedback:
    """Structured fit feedback from a review"""
    runs_small: bool = False
    runs_large: bool = False
    true_to_size: bool = False
    
    # Specific areas
    tight_chest: bool = False
    tight_shoulders: bool = False
    tight_arms: bool = False
    tight_waist: bool = False
    tight_hips: bool = False
    tight_thighs: bool = False
    tight_calves: bool = False
    
    loose_chest: bool = False
    loose_shoulders: bool = False
    loose_arms: bool = False
    loose_waist: bool = False
    loose_hips: bool = False
    loose_length: bool = False
    
    # Length issues
    too_short: bool = False
    too_long: bool = False
    perfect_length: bool = False
    
    # Size recommendations
    size_up: bool = False
    size_down: bool = False
    
    # Fit style
    fitted: bool = False
    relaxed: bool = False
    oversized: bool = False
    boxy: bool = False
    
    # Quality mentions
    stretchy: bool = False
    shrinks: bool = False
    stiff: bool = False
    
    # Confidence score
    confidence: float = 0.0
    extracted_phrases: List[str] = None

    def __post_init__(self):
        if self.extracted_phrases is None:
            self.extracted_phrases = []


class FitKeywordExtractor:
    """Extract fit-related information from review text"""
    
    # Comprehensive keyword patterns
    KEYWORDS = {
        # Overall sizing
        'runs_small': [
            r'\bruns?\s+small',
            r'\btoo\s+small',
            r'\bsmall\s+fit',
            r'\bsize\s+up',
            r'\border\s+up',
            r'\bgo\s+(?:a\s+)?size\s+up',
            r'\btight(?:er)?\s+than\s+expected',
            r'\bsnug(?:ger)?\s+than\s+expected',
            r'\btiny\b',
            r'\bpetite\s+sizing',
        ],
        
        'runs_large': [
            r'\bruns?\s+(?:a\s+bit\s+)?large',
            r'\btoo\s+(?:big|large)',
            r'\blarge\s+fit',
            r'\bsize\s+down',
            r'\border\s+down',
            r'\bgo\s+(?:a\s+)?size\s+down',
            r'\bloose(?:r)?\s+than\s+expected',
            r'\bbaggy',
            r'\boversize(?:d)?',
            r'\btoo\s+roomy',
        ],
        
        'true_to_size': [
            r'\btrue\s+to\s+size',
            r'\bfits?\s+(?:as\s+)?expected',
            r'\bfits?\s+perfect(?:ly)?',
            r'\bspot\s+on',
            r'\baccurate\s+siz(?:e|ing)',
            r'\bnormal\s+fit',
            r'\bstandard\s+fit',
        ],
        
        # Specific areas - Tight
        'tight_chest': [
            r'\btight\s+(?:in\s+(?:the\s+)?)?chest',
            r'\bsnug\s+(?:in\s+(?:the\s+)?)?chest',
            r'\bchest\s+(?:is\s+)?tight',
            r'\bchest\s+(?:is\s+)?snug',
            r'\bpulls?\s+(?:across\s+)?(?:the\s+)?chest',
        ],
        
        'tight_shoulders': [
            r'\btight\s+(?:in\s+(?:the\s+)?)?shoulders',
            r'\btight\s+(?:in\s+(?:the\s+)?)?armholes',
            r'\bshoulders?\s+(?:are\s+)?tight',
            r'\bshoulders?\s+(?:are\s+)?snug',
            r'\barmholes?\s+(?:are\s+)?tight',
        ],
        
        'tight_arms': [
            r'\btight\s+(?:in\s+(?:the\s+)?)?arms',
            r'\btight\s+(?:in\s+(?:the\s+)?)?sleeves',
            r'\barms\s+(?:are\s+)?tight',
            r'\bsleeves\s+(?:are\s+)?tight',
            r'\bbiceps?\s+(?:are\s+)?tight',
        ],
        
        'tight_waist': [
            r'\btight\s+(?:in\s+(?:the\s+)?)?waist',
            r'\bsnug\s+(?:in\s+(?:the\s+)?)?waist',
            r'\bwaist\s+(?:is\s+)?tight',
            r'\bwaist\s+(?:is\s+)?snug',
            r'\bmuffin\s+top',
        ],
        
        'tight_hips': [
            r'\btight\s+(?:in\s+(?:the\s+)?)?hips',
            r'\bsnug\s+(?:in\s+(?:the\s+)?)?hips',
            r'\bhips\s+(?:are\s+)?tight',
            r'\bhugs?\s+hips',
        ],
        
        'tight_thighs': [
            r'\btight\s+(?:in\s+(?:the\s+)?)?thighs',
            r'\btight\s+(?:in\s+(?:the\s+)?)?legs',
            r'\bthighs?\s+(?:are\s+)?tight',
            r'\blegs\s+(?:are\s+)?tight',
        ],
        
        'tight_calves': [
            r'\btight\s+(?:in\s+(?:the\s+)?)?calves',
            r'\bcalves\s+(?:are\s+)?tight',
        ],
        
        # Specific areas - Loose
        'loose_chest': [
            r'\bloose\s+(?:in\s+(?:the\s+)?)?chest',
            r'\bgap(?:s|ping)?\s+(?:in\s+(?:the\s+)?)?chest',
            r'\bchest\s+(?:is\s+)?loose',
            r'\bchest\s+(?:is\s+)?baggy',
        ],
        
        'loose_shoulders': [
            r'\bloose\s+(?:in\s+(?:the\s+)?)?shoulders',
            r'\bshoulders?\s+(?:are\s+)?loose',
            r'\bshoulders?\s+(?:are\s+)?baggy',
            r'\bdrops?\s+off\s+shoulders',
        ],
        
        'loose_arms': [
            r'\bloose\s+(?:in\s+(?:the\s+)?)?arms',
            r'\bloose\s+(?:in\s+(?:the\s+)?)?sleeves',
            r'\barms\s+(?:are\s+)?loose',
            r'\bsleeves\s+(?:are\s+)?(?:too\s+)?wide',
        ],
        
        'loose_waist': [
            r'\bloose\s+(?:in\s+(?:the\s+)?)?waist',
            r'\bwaist\s+(?:is\s+)?loose',
            r'\bwaist\s+(?:is\s+)?baggy',
            r'\bgap(?:s|ping)?\s+at\s+waist',
        ],
        
        'loose_hips': [
            r'\bloose\s+(?:in\s+(?:the\s+)?)?hips',
            r'\bhips\s+(?:are\s+)?loose',
            r'\bhips\s+(?:are\s+)?baggy',
        ],
        
        'loose_length': [
            r'\bloose\s+overall',
            r'\btoo\s+roomy',
            r'\bswims?\s+in\s+it',
            r'\bdrowning\s+in',
        ],
        
        # Length
        'too_short': [
            r'\btoo\s+short',
            r'\bshort(?:er)?\s+than\s+expected',
            r'\bshows?\s+(?:my\s+)?(?:stomach|midriff|belly)',
            r'\bbarely\s+covers',
            r'\bcrop(?:ped)?(?:per)?',
            r'\bhigh\s+water',
        ],
        
        'too_long': [
            r'\btoo\s+long',
            r'\blong(?:er)?\s+than\s+expected',
            r'\bdrag(?:s|ging)?\s+(?:on\s+)?(?:the\s+)?(?:floor|ground)',
            r'\bneed(?:s)?\s+to\s+hem',
            r'\bpuddles\s+at\s+(?:the\s+)?(?:feet|ankles)',
        ],
        
        'perfect_length': [
            r'\bperfect\s+length',
            r'\blength\s+(?:is\s+)?perfect',
            r'\blength\s+(?:is\s+)?good',
            r'\bhit(?:s)?\s+(?:just\s+)?(?:right|where\s+expected)',
        ],
        
        # Size recommendations
        'size_up': [
            r'\bsize\s+up',
            r'\border\s+(?:a\s+)?size\s+up',
            r'\bgo\s+up\s+(?:a\s+)?size',
            r'\bget\s+(?:a\s+)?(?:the\s+)?larger\s+size',
            r'\bwish\s+(?:I|i)\s+(?:got|ordered)\s+(?:a\s+)?(?:size\s+)?(?:bigger|larger)',
            r'\bshould\s+have\s+sized\s+up',
        ],
        
        'size_down': [
            r'\bsize\s+down',
            r'\border\s+(?:a\s+)?size\s+down',
            r'\bgo\s+down\s+(?:a\s+)?size',
            r'\bget\s+(?:a\s+)?(?:the\s+)?smaller\s+size',
            r'\bwish\s+(?:I|i)\s+(?:got|ordered)\s+(?:a\s+)?(?:size\s+)?smaller',
            r'\bshould\s+have\s+sized\s+down',
        ],
        
        # Fit styles
        'fitted': [
            r'\bfitted\b',
            r'\bform[\s-]fitting',
            r'\bhugs?\s+(?:my\s+)?(?:curves|body|figure)',
            r'\bshowcase(?:s)?\s+(?:my\s+)?(?:curves|figure)',
            r'\bslim\s+fit',
        ],
        
        'relaxed': [
            r'\brelaxed\s+fit',
            r'\bcomfortable\s+fit',
            r'\beasy\s+fit',
            r'\bnot\s+tight',
            r'\broom(?:y)?\s+(?:but\s+not\s+baggy)?',
        ],
        
        'oversized': [
            r'\boversized?',
            r'\bintentionally\s+big',
            r'\bmeant\s+to\s+be\s+big',
            r'\bdropp(?:y|ed)',
        ],
        
        'boxy': [
            r'\bboxy\b',
            r'\bstraight\s+cut',
            r'\bnot\s+fitted',
            r'\black(?:s)?\s+shape',
        ],
        
        # Material/Quality
        'stretchy': [
            r'\bstretchy',
            r'\bstretch(?:es)?',
            r'\bgive(?:s)?',
            r'\bhas\s+stretch',
            r'\belastic',
        ],
        
        'shrinks': [
            r'\bshrink(?:s|age)?',
            r'\bshrank',
            r'\bshrunk',
            r'\bgot\s+smaller\s+after\s+wash',
        ],
        
        'stiff': [
            r'\bstiff',
            r'\brigid',
            r'\bno\s+give',
            r'\bnot\s+stretchy',
            r'\bunforgiving',
        ],
    }
    
    def extract(self, review_text: str) -> FitFeedback:
        """Extract all fit feedback from review text"""
        
        text_lower = review_text.lower()
        feedback = FitFeedback()
        match_count = 0
        
        for field, patterns in self.KEYWORDS.items():
            for pattern in patterns:
                matches = re.findall(pattern, text_lower, re.IGNORECASE)
                if matches:
                    setattr(feedback, field, True)
                    feedback.extracted_phrases.extend(matches)
                    match_count += 1
                    break  # Found match for this field
        
        # Calculate confidence based on number of mentions
        feedback.confidence = min(match_count / 3.0, 1.0)
        
        return feedback
    
    def get_fit_consensus(self, feedbacks: List[FitFeedback]) -> Dict:
        """Aggregate multiple feedbacks into consensus"""
        
        if not feedbacks:
            return {'error': 'No feedback provided'}
        
        total = len(feedbacks)
        
        return {
            'total_reviews': total,
            
            # Overall sizing
            'runs_small_pct': sum(f.runs_small for f in feedbacks) / total * 100,
            'runs_large_pct': sum(f.runs_large for f in feedbacks) / total * 100,
            'true_to_size_pct': sum(f.true_to_size for f in feedbacks) / total * 100,
            
            # Common tight areas
            'tight_chest_pct': sum(f.tight_chest for f in feedbacks) / total * 100,
            'tight_waist_pct': sum(f.tight_waist for f in feedbacks) / total * 100,
            'tight_hips_pct': sum(f.tight_hips for f in feedbacks) / total * 100,
            'tight_thighs_pct': sum(f.tight_thighs for f in feedbacks) / total * 100,
            
            # Common loose areas
            'loose_waist_pct': sum(f.loose_waist for f in feedbacks) / total * 100,
            'loose_shoulders_pct': sum(f.loose_shoulders for f in feedbacks) / total * 100,
            
            # Length
            'too_short_pct': sum(f.too_short for f in feedbacks) / total * 100,
            'too_long_pct': sum(f.too_long for f in feedbacks) / total * 100,
            
            # Recommendations
            'size_up_pct': sum(f.size_up for f in feedbacks) / total * 100,
            'size_down_pct': sum(f.size_down for f in feedbacks) / total * 100,
            
            # Fit styles
            'fitted_pct': sum(f.fitted for f in feedbacks) / total * 100,
            'relaxed_pct': sum(f.relaxed for f in feedbacks) / total * 100,
            'oversized_pct': sum(f.oversized for f in feedbacks) / total * 100,
            
            # Material
            'stretchy_pct': sum(f.stretchy for f in feedbacks) / total * 100,
            'shrinks_pct': sum(f.shrinks for f in feedbacks) / total * 100,
            
            # Overall confidence
            'confidence': sum(f.confidence for f in feedbacks) / total,
        }


# Example usage
if __name__ == "__main__":
    extractor = FitKeywordExtractor()
    
    # Test reviews
    reviews = [
        "Love this top! Runs a bit small though, I'd size up. Perfect length!",
        "Fits true to size. Slightly tight in the chest but stretchy material.",
        "Too baggy in the waist for me. Size down if you want a fitted look.",
    ]
    
    feedbacks = [extractor.extract(r) for r in reviews]
    
    for i, fb in enumerate(feedbacks, 1):
        print(f"\nReview {i}:")
        print(f"  Runs small: {fb.runs_small}")
        print(f"  Size up: {fb.size_up}")
        print(f"  True to size: {fb.true_to_size}")
        print(f"  Confidence: {fb.confidence:.2f}")
        print(f"  Phrases: {fb.extracted_phrases}")
    
    print("\n" + "="*50)
    consensus = extractor.get_fit_consensus(feedbacks)
    print("\nConsensus:")
    print(f"  Runs small: {consensus['runs_small_pct']:.1f}%")
    print(f"  True to size: {consensus['true_to_size_pct']:.1f}%")
    print(f"  Size up: {consensus['size_up_pct']:.1f}%")
