import { supabase } from '../lib/supabase';

const API_URL = process.env.EXPO_PUBLIC_API_URL || 'http://localhost:8000';

async function authHeaders(isMultipart = false): Promise<Record<string, string>> {
  const { data: { session } } = await supabase.auth.getSession();
  const token = session?.access_token;
  return {
    ...(isMultipart ? {} : { 'Content-Type': 'application/json' }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: {
      ...(await authHeaders()),
      ...(options.headers || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return await res.json() as T;
}

export interface ExperienceHomeProduct {
  product_id: string;
  name: string;
  brand: string;
  category?: string;
  price?: number;
  currency?: string;
  primary_image_url?: string;
  buy_url?: string;
  source_url?: string;
  source_type?: string;
  fit_note?: string;
  stylist_explanation?: string;
  match_score?: number;
  style_tags?: string[];
  occasion_tags?: string[];
}

export interface ExperienceHomeResponse {
  wardrobe_stats: { total: number; analyzed: number; categories: string[] };
  fit_profile: {
    measurements?: Record<string, number | null>;
    ideal_fit?: Record<string, string>;
    fit_goals?: string[];
    occasion_focus?: string[];
    avatar_profile?: any;
    completeness?: number;
    is_ready_for_fit?: boolean;
  };
  gap_cards: Array<{ title: string; description: string; target_category?: string | null; priority?: number }>;
  categories: string[];
  recommendations: ExperienceHomeProduct[];
  trending: ExperienceHomeProduct[];
  recent_wardrobe: any[];
  recent_views: ExperienceHomeProduct[];
}

export interface FitProfilePayload {
  height?: number | null;
  weight?: number | null;
  chest?: number | null;
  waist?: number | null;
  hips?: number | null;
  inseam?: number | null;
  shoulder_width?: number | null;
  preferred_fit_tops?: string;
  preferred_fit_bottoms?: string;
  preferred_fit_outerwear?: string;
  fit_goals?: string[];
  occasion_focus?: string[];
}

export interface AvatarProfilePayload {
  body_shape?: string;
  skin_tone?: string;
  hair_style?: string;
  pose?: string;
  notes?: string;
  dimensions_override?: Record<string, number>;
}

export const ExperienceService = {
  async getHome(limit = 8) {
    return api<ExperienceHomeResponse>(`/api/experience/home?limit=${limit}`);
  },
  async getFitProfile() {
    return api<any>('/api/experience/fit-profile');
  },
  async saveFitProfile(payload: FitProfilePayload) {
    return api<any>('/api/experience/fit-profile', {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },
  async getAvatarProfile() {
    return api<any>('/api/experience/avatar-profile');
  },
  async saveAvatarProfile(payload: AvatarProfilePayload) {
    return api<any>('/api/experience/avatar-profile', {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },
  async buildOutfit(payload: {
    base_item_id: string;
    target_category?: string;
    occasion?: string | null;
    max_price?: number | null;
    recommendation_goal_prompt?: string | null;
    upload_type_hint?: string | null;
    use_live_web?: boolean;
    limit?: number;
  }) {
    return api<any>('/api/experience/outfit-builder', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  async recordProductView(productId: string) {
    return api<any>('/api/experience/product-view', {
      method: 'POST',
      body: JSON.stringify({ product_id: productId }),
    });
  },
  async submitFitFeedback(payload: { product_id: string; recommended_size: string; actual_fit: string; product_measurements_snapshot?: Record<string, any> }) {
    return api<any>('/api/experience/fit-feedback', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  async affiliateStatus() {
    return api<any>('/api/experience/affiliate/status');
  },
};
