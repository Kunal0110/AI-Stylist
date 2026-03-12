import { createClient } from '@supabase/supabase-js'

const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL!
const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!

export const supabase = createClient(supabaseUrl, supabaseAnonKey)

export const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

export async function apiRequest(path: string, options: RequestInit = {}) {
    const { data: { session } } = await supabase.auth.getSession()
    const token = session?.access_token

    const res = await fetch(`${API_URL}${path}`, {
        ...options,
        headers: {
            'Content-Type': 'application/json',
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
            ...options.headers,
        },
    })

    if (!res.ok) {
        const err = await res.text()
        throw new Error(err || `HTTP ${res.status}`)
    }
    return res.json()
}

export async function apiMultipartRequest(path: string, formData: FormData, options: RequestInit = {}) {
    const { data: { session } } = await supabase.auth.getSession()
    const token = session?.access_token

    const headers = new Headers(options.headers || {})
    if (token) headers.set('Authorization', `Bearer ${token}`)

    const res = await fetch(`${API_URL}${path}`, {
        ...options,
        method: options.method || 'POST',
        headers,
        body: formData,
    })

    if (!res.ok) {
        const err = await res.text()
        throw new Error(err || `HTTP ${res.status}`)
    }
    return res.json()
}
