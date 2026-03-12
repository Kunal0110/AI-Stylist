"""
Identity regression tests.

These cases act as a stable golden set for title grouping and duplicate detection.
"""

from worker.identity_resolver import extract_base_title, run_splink_dedup


def test_extract_base_title_regression_cases():
    cases = [
        ("Classic T-Shirt | Navy Blue", "Classic T-Shirt"),
        ("The Waffle Henley in Heather Olive", "The Waffle Henley"),
        ("Way-High Utility Jean - Ecru", "Way-High Utility Jean"),
        ("Robin Textured Sweater Vest", "Robin Textured Sweater Vest"),
        ("Core Oxford Shirt", "Core Oxford Shirt"),
    ]
    for raw, expected in cases:
        assert extract_base_title(raw) == expected


def test_splink_fallback_dedup_regression():
    # Exact GTIN match must merge.
    exact = run_splink_dedup(
        [
            {
                "id_a": "a1",
                "id_b": "b1",
                "gtin_a": "12345",
                "gtin_b": "12345",
                "embedding_a": None,
                "embedding_b": None,
            }
        ],
        threshold=0.95,
    )
    assert ("a1", "b1") in exact

    # High cosine similarity must merge in fallback mode.
    high_sim = run_splink_dedup(
        [
            {
                "id_a": "a2",
                "id_b": "b2",
                "gtin_a": None,
                "gtin_b": None,
                "embedding_a": [1.0, 0.0, 0.0],
                "embedding_b": [0.999, 0.001, 0.0],
            }
        ],
        threshold=0.90,
    )
    assert ("a2", "b2") in high_sim

    # Low similarity must not merge.
    low_sim = run_splink_dedup(
        [
            {
                "id_a": "a3",
                "id_b": "b3",
                "gtin_a": None,
                "gtin_b": None,
                "embedding_a": [1.0, 0.0, 0.0],
                "embedding_b": [0.0, 1.0, 0.0],
            }
        ],
        threshold=0.90,
    )
    assert ("a3", "b3") not in low_sim
