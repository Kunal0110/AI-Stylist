import { supabase } from '../lib/supabase';

const API_URL = process.env.EXPO_PUBLIC_API_URL || 'http://localhost:8000';

export interface ReasonItem {
    type:
        | 'visual_similarity'
        | 'category_match'
        | 'color_match'
        | 'return_policy'
        | 'size_confidence'
        | 'geometry_fit'
        | 'style_alignment';
    evidence: string;
}

export interface Recommendation {
    product_id: string;
    source_id: string;
    name: string;
    brand: string;
    category: string;
    color?: string;
    price?: number;
    image_url?: string;
    similarity_score: number;
    rerank_score: number;
    source_type?: 'catalog' | 'live_web';
    buy_url?: string;
    fit_note?: string;
    style_tags?: string[];
    occasion_tags?: string[];
    stylist_explanation?: string;
    reasons: ReasonItem[];
}

export interface FindSimilarResponse {
    item_id: string;
    results: Recommendation[];
    total: number;
}

export interface FindSimilarFilters {
    limit?: number;
    color?: string;
    max_price?: number;
    fit_type?: string;
    target_category?: string;
    use_live_web?: boolean;
    occasion?: string;
}

export const RecommendationService = {
    async findSimilar(
        wardrobeItemId: string,
        filters: FindSimilarFilters = {}
    ): Promise<FindSimilarResponse | null> {
        try {
            const { data: { session } } = await supabase.auth.getSession();
            const token = session?.access_token;
            const headers: Record<string, string> = {
                'Content-Type': 'application/json',
            };
            if (token) headers['Authorization'] = `Bearer ${token}`;

            const res = await fetch(
                `${API_URL}/api/wardrobe/${wardrobeItemId}/find-similar`,
                {
                    method: 'POST',
                    headers,
                    body: JSON.stringify({
                        limit: filters.limit ?? 10,
                        color: filters.color ?? null,
                        max_price: filters.max_price ?? null,
                        fit_type: filters.fit_type ?? null,
                        target_category: filters.target_category ?? null,
                        use_live_web: filters.use_live_web ?? true,
                        occasion: filters.occasion ?? null,
                    }),
                }
            );

            if (res.status === 404) return null;
            if (!res.ok) throw new Error(`Recommendation API error: ${res.status}`);
            return await res.json() as FindSimilarResponse;
        } catch (e) {
            console.warn('RecommendationService.findSimilar error:', e);
            return null;
        }
    },
};
