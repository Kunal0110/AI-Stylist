import { supabase } from '../lib/supabase';
import { WardrobeItem } from '../types';

const API_URL = process.env.EXPO_PUBLIC_API_URL || 'http://localhost:8000';

async function authHeaders(isMultipart = false): Promise<Record<string, string>> {
    const { data: { session } } = await supabase.auth.getSession();
    const token = session?.access_token;
    return {
        ...(isMultipart ? {} : { 'Content-Type': 'application/json' }),
        ...(token ? { 'Authorization': `Bearer ${token}` } : {}),
    };
}

export const WardrobeService = {
    async getItems() {
        const res = await fetch(`${API_URL}/api/wardrobe/items`, {
            headers: await authHeaders(),
        });
        if (!res.ok) throw new Error(`Failed to fetch items: ${res.status}`);
        const payload = await res.json();
        return (payload.items || []) as WardrobeItem[];
    },

    async getItem(id: string) {
        const res = await fetch(`${API_URL}/api/wardrobe/${id}`, {
            headers: await authHeaders(),
        });
        if (!res.ok) throw new Error(`Failed to fetch item: ${res.status}`);
        return await res.json() as WardrobeItem;
    },

    async getStatus(id: string) {
        const res = await fetch(`${API_URL}/api/wardrobe/${id}/status`, {
            headers: await authHeaders(),
        });
        if (!res.ok) throw new Error(`Failed to fetch status: ${res.status}`);
        return await res.json() as WardrobeItem;
    },

    async uploadItem(uri: string, options?: { uploadTypeHint?: string | null; recommendationGoalPrompt?: string | null }) {
        const formData = new FormData();
        formData.append('file', {
            uri,
            name: `${Date.now()}.jpg`,
            type: 'image/jpeg',
        } as any);
        if (options?.uploadTypeHint?.trim()) {
            formData.append('upload_type_hint', options.uploadTypeHint.trim());
        }
        if (options?.recommendationGoalPrompt?.trim()) {
            formData.append('recommendation_goal_prompt', options.recommendationGoalPrompt.trim());
        }

        const res = await fetch(`${API_URL}/api/wardrobe/upload`, {
            method: 'POST',
            headers: await authHeaders(true),
            body: formData,
        });
        if (!res.ok) {
            const text = await res.text();
            throw new Error(text || `Upload failed: ${res.status}`);
        }
        return await res.json() as WardrobeItem;
    },

    async deleteItem(id: string) {
        const res = await fetch(`${API_URL}/api/wardrobe/${id}`, {
            method: 'DELETE',
            headers: await authHeaders(),
        });
        if (!res.ok) {
            const text = await res.text();
            throw new Error(text || `Failed to delete item: ${res.status}`);
        }
        return await res.json();
    },
};
