export interface WardrobeItem {
    id: string;
    user_id: string;
    image_url: string;
    mask_url?: string;
    category?: string;
    color?: string;
    fit_type?: string;
    upload_type_hint?: string;
    recommendation_goal_prompt?: string;
    recommendation_intent?: any;
    status: 'pending' | 'processing' | 'analyzed' | 'completed' | 'failed';
    created_at: string;
    landmarks?: any; // JSONB
    embedding?: number[];
    anchor_measurement?: number;
    error_message?: string;
}
