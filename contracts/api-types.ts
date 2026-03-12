// Shared API types derived from the backend OpenAPI contract.
// Regenerate from /contracts/openapi.json when the API surface changes.

export interface ApiWardrobeItem {
  id: string;
  user_id: string;
  image_url?: string;
  mask_url?: string;
  category?: string;
  color?: string;
  fit_type?: string;
  status: "pending" | "processing" | "analyzed" | "completed" | "failed";
  landmarks?: Record<string, unknown>;
  anchor_measurement?: number;
  error_message?: string;
  created_at?: string;
  updated_at?: string;
}

export interface ApiRecommendationReason {
  type: string;
  evidence: string;
}

export interface ApiRecommendation {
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
  reasons: ApiRecommendationReason[];
}

