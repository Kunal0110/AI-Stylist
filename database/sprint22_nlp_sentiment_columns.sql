-- Phase 20: NLP Sentiment Analysis columns on confidence_facts
-- Stores per-product sentiment scores extracted by DistilBERT zero-shot classifier

ALTER TABLE confidence_facts
    ADD COLUMN IF NOT EXISTS fit_sentiment      NUMERIC(5,4) DEFAULT NULL,
    ADD COLUMN IF NOT EXISTS quality_sentiment   NUMERIC(5,4) DEFAULT NULL,
    ADD COLUMN IF NOT EXISTS comfort_sentiment   NUMERIC(5,4) DEFAULT NULL,
    ADD COLUMN IF NOT EXISTS sentiment_model     TEXT DEFAULT NULL,
    ADD COLUMN IF NOT EXISTS sentiment_updated_at TIMESTAMP WITH TIME ZONE DEFAULT NULL;

COMMENT ON COLUMN confidence_facts.fit_sentiment IS 'NLP-derived fit sentiment score (0=bad fit, 1=perfect fit) from review text analysis';
COMMENT ON COLUMN confidence_facts.quality_sentiment IS 'NLP-derived quality sentiment score (0=low quality, 1=high quality)';
COMMENT ON COLUMN confidence_facts.comfort_sentiment IS 'NLP-derived comfort sentiment score (0=uncomfortable, 1=comfortable)';
COMMENT ON COLUMN confidence_facts.sentiment_model IS 'Model used: e.g. typeform/distilbert-base-uncased-mnli';
