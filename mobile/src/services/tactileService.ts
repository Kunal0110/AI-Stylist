import { supabase } from '../lib/supabase';

const API_URL = process.env.EXPO_PUBLIC_API_URL || 'http://localhost:8000';

export interface AspectDistribution {
    positive: number;
    negative: number;
    neutral: number;
    n: number;
}

export interface TactileDistribution {
    product_id: string;
    softness?: AspectDistribution;
    fabric?: AspectDistribution;
    stretch?: AspectDistribution;
    durability?: AspectDistribution;
    fit?: AspectDistribution;
    sizing?: AspectDistribution;
    review_count: number;
    model_version?: string;
    computed_at?: string;
    is_reliable: boolean;
}

export const TactileService = {
    /**
     * Fetch tactile distribution for a product.
     * Returns null if no data has been computed yet.
     */
    async getTactileDistribution(productId: string): Promise<TactileDistribution | null> {
        try {
            const { data: { session } } = await supabase.auth.getSession();
            const token = session?.access_token;
            const headers: Record<string, string> = {};
            if (token) headers['Authorization'] = `Bearer ${token}`;

            const res = await fetch(`${API_URL}/api/wardrobe/products/${productId}/tactile`, {
                headers,
            });

            if (res.status === 404) return null;
            if (!res.ok) throw new Error(`Tactile API error: ${res.status}`);

            return await res.json() as TactileDistribution;
        } catch (e) {
            console.warn('TactileService.getTactileDistribution error:', e);
            return null;
        }
    },
};
