'use client'

import { Suspense, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'next/navigation'
import { apiRequest } from '@/lib/supabase'
import { AlertCircle, Clock3, RefreshCw, Shirt, Sparkles, Trash2, WandSparkles, Zap } from 'lucide-react'
import ProductDetailDrawer, { ProductDrawerItem } from '@/components/ProductDetailDrawer'
import DynamicInsights from '@/components/DynamicInsights'
import { FuturisticCardGridSkeleton, FuturisticLoading } from '@/components/FuturisticLoading'
import TooltipBadge from '@/components/TooltipBadge'

interface WardrobeItem {
    id: string
    image_url: string
    category?: string
    color?: string
    status: 'pending' | 'processing' | 'analyzed' | 'failed'
    created_at: string
}

interface Reason {
    type: string
    evidence: string
}

interface Recommendation {
    product_id: string
    name: string
    brand: string
    category: string
    gender?: string
    color?: string
    price?: number
    image_url?: string
    source_type?: string
    fit_note?: string
    stylist_explanation?: string
    similarity_score: number
    match_score?: number
    confidence_summary?: {
        fit_confidence_label?: string | null
        return_flexibility_label?: string | null
    }
    review_summary?: {
        review_count: number
        average_rating?: number | null
        summary_lines?: string[]
    }
    review_confidence_summary?: {
        label?: string
        tone?: 'high' | 'medium' | 'low'
        detail?: string
    }
    size_recommendation_by_brand_chart?: {
        recommended_size?: string
        confidence?: number
        confidence_label?: string
        sizing_confidence_source?: string
    }
    sizing_confidence_source_label?: string
    availability_summary?: {
        in_stock?: boolean | null
        last_checked_label?: string | null
        is_stale?: boolean
    }
    price_change_summary?: {
        changed?: boolean
        direction?: 'up' | 'down' | 'same'
    }
    reasons: Reason[]
}

const STATUS_CONFIG = {
    analyzed: { label: 'Analyzed', color: 'text-emerald-700 bg-emerald-50 border-emerald-200', icon: Zap },
    processing: { label: 'Processing', color: 'text-blue-700 bg-blue-50 border-blue-200', icon: RefreshCw },
    pending: { label: 'Pending', color: 'text-amber-700 bg-amber-50 border-amber-200', icon: Clock3 },
    failed: { label: 'Failed', color: 'text-red-700 bg-red-50 border-red-200', icon: AlertCircle },
}

function WardrobeContent() {
    const searchParams = useSearchParams()
    const uploadedId = searchParams.get('uploaded') || ''
    const uploadedGoal = searchParams.get('goal') || ''
    const uploadedTypeHint = searchParams.get('uploadType') || ''

    const [items, setItems] = useState<WardrobeItem[]>([])
    const [loading, setLoading] = useState(true)
    const [filter, setFilter] = useState<string>('all')
    const [recommendations, setRecommendations] = useState<Recommendation[]>([])
    const [recommendationLoading, setRecommendationLoading] = useState(false)
    const [statusMessage, setStatusMessage] = useState('')
    const [deletingId, setDeletingId] = useState<string | null>(null)
    const [selectedProduct, setSelectedProduct] = useState<ProductDrawerItem | null>(null)

    useEffect(() => {
        apiRequest('/api/wardrobe/items')
            .then(d => setItems(d.items || []))
            .catch(() => setItems([]))
            .finally(() => setLoading(false))
    }, [])

    const uploadedItem = useMemo(() => items.find(i => i.id === uploadedId), [items, uploadedId])

    const loadRecommendations = async (itemId: string) => {
        setRecommendationLoading(true)
        setStatusMessage('')
        try {
            const res = await apiRequest(`/api/wardrobe/${itemId}/find-similar`, {
                method: 'POST',
                body: JSON.stringify({
                    limit: 8,
                    use_live_web: true,
                    recommendation_goal_prompt: uploadedGoal || null,
                    upload_type_hint: uploadedTypeHint || null,
                }),
            })
            setRecommendations(res.results || [])
            if ((res.results || []).length === 0) {
                setStatusMessage('No matches found yet. Try a different clothing type filter.')
            }
        } catch {
            setRecommendations([])
            setStatusMessage('Unable to fetch recommendations right now.')
        } finally {
            setRecommendationLoading(false)
        }
    }

    useEffect(() => {
        if (!uploadedId || !uploadedItem) return

        if (uploadedItem.status === 'analyzed') {
            loadRecommendations(uploadedItem.id)
            return
        }

        let tries = 0
        setStatusMessage('Analyzing your uploaded item. Recommendations will appear automatically.')

        const timer = setInterval(async () => {
            tries += 1
            try {
                const statusRes = await apiRequest(`/api/wardrobe/${uploadedItem.id}/status`)
                if (statusRes.status === 'analyzed') {
                    clearInterval(timer)
                    setItems(prev => prev.map(i => (i.id === uploadedItem.id ? { ...i, status: 'analyzed' } : i)))
                    setStatusMessage('Analysis complete. Loading recommendations...')
                    loadRecommendations(uploadedItem.id)
                } else if (statusRes.status === 'failed') {
                    clearInterval(timer)
                    setStatusMessage('Image analysis failed. Please try another image.')
                } else if (tries >= 12) {
                    clearInterval(timer)
                    setStatusMessage('Still processing. Refresh this page in a minute to see recommendations.')
                }
            } catch {
                if (tries >= 12) {
                    clearInterval(timer)
                    setStatusMessage('Status check timed out. Please refresh to retry.')
                }
            }
        }, 5000)

        return () => clearInterval(timer)
    }, [uploadedId, uploadedItem])

    const categories = ['all', ...Array.from(new Set(items.map(i => i.category).filter((c): c is string => !!c)))]
    const filtered = filter === 'all' ? items : items.filter(i => i.category === filter)

    if (loading) {
        return (
            <div className="p-8 max-w-7xl mx-auto text-gray-900 bg-white min-h-screen">
                <FuturisticLoading
                    compact
                    title="Loading your wardrobe"
                    subtitle="Fetching uploads, analysis states, and personalized recommendation context..."
                    className="mb-6"
                />
                <FuturisticCardGridSkeleton cards={8} />
            </div>
        )
    }

    const deleteWardrobeItem = async (itemId: string) => {
        const target = items.find(i => i.id === itemId)
        const label = target?.category ? `${target.category} item` : 'this item'
        const ok = window.confirm(`Delete ${label} from My Wardrobe? This removes the uploaded image and derived analysis artifacts.`)
        if (!ok) return

        setDeletingId(itemId)
        try {
            await apiRequest(`/api/wardrobe/${itemId}`, { method: 'DELETE' })
            setItems(prev => prev.filter(i => i.id !== itemId))
            if (uploadedId === itemId) {
                setRecommendations([])
                setStatusMessage('Uploaded item deleted from your wardrobe.')
            }
        } catch (e) {
            alert(e instanceof Error ? e.message : 'Failed to delete item')
        } finally {
            setDeletingId(null)
        }
    }

    return (
        <div className="p-8 max-w-7xl mx-auto text-gray-900 bg-white min-h-screen">
            <div className="mb-7">
                <h1 className="text-3xl font-bold">My Wardrobe</h1>
                <p className="text-gray-600 mt-1 text-sm">
                    {items.length} items · {items.filter(i => i.status === 'analyzed').length} analyzed
                </p>
            </div>

            {uploadedItem && (
                <section className="rounded-3xl border border-indigo-200 bg-indigo-50 p-5 mb-6">
                    <div className="flex items-center gap-2 mb-2">
                        <Sparkles className="w-4 h-4 text-indigo-700" />
                        <h2 className="text-lg font-semibold text-indigo-900">Latest Upload Recommendations</h2>
                    </div>
                    <p className="text-sm text-indigo-800">
                        Item: <span className="font-semibold capitalize">{uploadedItem.category || 'Uncategorized'}</span>
                    </p>
                    {(uploadedTypeHint || uploadedGoal) && (
                        <div className="mt-2 rounded-xl border border-indigo-200 bg-white p-3 text-xs text-indigo-800 space-y-1">
                            {uploadedTypeHint && <p><span className="font-semibold">Upload type hint:</span> {uploadedTypeHint}</p>}
                            {uploadedGoal && <p><span className="font-semibold">Recommendation goal:</span> {uploadedGoal}</p>}
                        </div>
                    )}
                    {statusMessage && <p className="text-sm text-indigo-700 mt-2">{statusMessage}</p>}
                    <div className="mt-3">
                        <button
                            onClick={() => deleteWardrobeItem(uploadedItem.id)}
                            disabled={deletingId === uploadedItem.id}
                            className="inline-flex items-center gap-2 px-3 py-2 rounded-xl border border-indigo-200 bg-white text-indigo-700 text-sm font-semibold hover:bg-indigo-100 disabled:opacity-50"
                        >
                            {deletingId === uploadedItem.id ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Trash2 className="w-4 h-4" />}
                            Delete Upload
                        </button>
                    </div>

                    {recommendationLoading && (
                        <div className="mt-4">
                            <FuturisticLoading
                                compact
                                title="Loading recommendations"
                                subtitle="Re-ranking fit, color harmony, and brand sizing for your latest upload..."
                            />
                        </div>
                    )}

                    {!recommendationLoading && recommendations.length > 0 && (
                        <>
                            <DynamicInsights items={recommendations} className="mt-4" compact />
                            <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3 mt-4">
                                {recommendations.map((rec, idx) => (
                                    <article key={`${rec.product_id || 'rec'}-${idx}`} className="rounded-2xl border border-indigo-200 bg-white p-2">
                                        <button
                                            type="button"
                                            onClick={() => setSelectedProduct({
                                                product_id: rec.product_id,
                                                name: rec.name,
                                                brand: rec.brand,
                                                category: rec.category,
                                                gender: rec.gender,
                                                price: rec.price,
                                                image_url: rec.image_url,
                                                primary_image_url: rec.image_url,
                                                source_type: rec.source_type,
                                                fit_note: rec.fit_note,
                                                stylist_explanation: rec.stylist_explanation,
                                                confidence_summary: rec.confidence_summary,
                                                review_summary: rec.review_summary,
                                                review_confidence_summary: rec.review_confidence_summary,
                                                size_recommendation_by_brand_chart: rec.size_recommendation_by_brand_chart,
                                                sizing_confidence_source_label: rec.sizing_confidence_source_label,
                                                availability_summary: rec.availability_summary,
                                                price_change_summary: rec.price_change_summary,
                                                reasons: rec.reasons,
                                            })}
                                            className="w-full text-left"
                                        >
                                            <div className="aspect-[3/4] rounded-xl bg-gray-100 overflow-hidden">
                                                {rec.image_url ? (
                                                    <img src={rec.image_url} alt={rec.name} className="w-full h-full object-cover" />
                                                ) : (
                                                    <div className="w-full h-full flex items-center justify-center text-gray-400">
                                                        <Shirt className="w-6 h-6" />
                                                    </div>
                                                )}
                                            </div>
                                        </button>
                                        <p className="text-xs text-gray-500 mt-2 truncate">{rec.brand}</p>
                                        <p className="text-sm font-semibold line-clamp-2">{rec.name}</p>
                                        <div className="flex flex-wrap gap-1 mt-1">
                                            {rec.category && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-gray-200 bg-gray-50 capitalize">{rec.category}</span>}
                                            {rec.gender && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-gray-200 bg-gray-50 capitalize">{rec.gender}</span>}
                                            {rec.confidence_summary?.fit_confidence_label && (
                                                <TooltipBadge tooltip={(rec.confidence_summary as any).fit_confidence_reasons?.map((r: any) => `${r.label}: ${r.detail}`).join('\n') || ''}>
                                                    <span className={`px-1.5 py-0.5 rounded-md text-[10px] border font-semibold ${rec.confidence_summary.fit_confidence_label === 'High'
                                                        ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                                                        : rec.confidence_summary.fit_confidence_label === 'Medium'
                                                            ? 'border-amber-200 bg-amber-50 text-amber-700'
                                                            : 'border-rose-200 bg-rose-50 text-rose-700'
                                                        }`}>Fit: {rec.confidence_summary.fit_confidence_label}</span>
                                                </TooltipBadge>
                                            )}
                                            {rec.confidence_summary?.return_flexibility_label && (
                                                <TooltipBadge tooltip={(rec.confidence_summary as any).return_flexibility_reasons?.map((r: any) => `${r.label}: ${r.detail}`).join('\n') || ''}>
                                                    <span className={`px-1.5 py-0.5 rounded-md text-[10px] border font-semibold ${rec.confidence_summary.return_flexibility_label === 'Easy returns'
                                                        ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                                                        : rec.confidence_summary.return_flexibility_label === 'Final sale risk'
                                                            ? 'border-rose-200 bg-rose-50 text-rose-700'
                                                            : 'border-amber-200 bg-amber-50 text-amber-700'
                                                        }`}>{rec.confidence_summary.return_flexibility_label}</span>
                                                </TooltipBadge>
                                            )}
                                            {rec.availability_summary?.in_stock === true && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-emerald-200 bg-emerald-50 text-emerald-700">In stock</span>}
                                            {rec.availability_summary?.is_stale && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-amber-200 bg-amber-50 text-amber-700">Stock may be stale</span>}
                                            {rec.price_change_summary?.changed && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-gray-200 bg-gray-50 text-gray-700">{rec.price_change_summary.direction === 'down' ? 'Price drop' : 'Price change'}</span>}
                                            {rec.review_confidence_summary?.label && <TooltipBadge tooltip={rec.review_confidence_summary.detail || ''}><span className={`px-1.5 py-0.5 rounded-md text-[10px] border ${rec.review_confidence_summary.tone === 'high' ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : rec.review_confidence_summary.tone === 'medium' ? 'border-amber-200 bg-amber-50 text-amber-700' : 'border-rose-200 bg-rose-50 text-rose-700'}`}>{rec.review_confidence_summary.label}</span></TooltipBadge>}
                                        </div>
                                        {rec.fit_note && <p className="text-xs text-gray-600 mt-1 line-clamp-2">Fit: {rec.fit_note}</p>}
                                        {rec.review_summary?.summary_lines?.[0] && <p className="text-[11px] text-gray-600 mt-1 line-clamp-2">Shoppers say: {rec.review_summary.summary_lines[0]}</p>}
                                        {rec.size_recommendation_by_brand_chart?.recommended_size && <p className="text-[11px] text-emerald-700 mt-1 line-clamp-1">Brand chart size: {rec.size_recommendation_by_brand_chart.recommended_size}</p>}
                                        {rec.stylist_explanation && (
                                            <p className="text-xs text-indigo-700 mt-1 line-clamp-3">
                                                <WandSparkles className="w-3 h-3 inline mr-1" />
                                                {rec.stylist_explanation}
                                            </p>
                                        )}
                                        <p className="text-xs text-gray-600 mt-1">{rec.match_score != null ? `Outfit match: ${Math.round(Math.max(0, rec.match_score) * 100)}%` : `Visual similarity: ${Math.round(Math.max(0, rec.similarity_score) * 100)}%`}</p>
                                        <button
                                            type="button"
                                            onClick={() => setSelectedProduct({
                                                product_id: rec.product_id,
                                                name: rec.name,
                                                brand: rec.brand,
                                                category: rec.category,
                                                gender: rec.gender,
                                                price: rec.price,
                                                image_url: rec.image_url,
                                                primary_image_url: rec.image_url,
                                                source_type: rec.source_type,
                                                fit_note: rec.fit_note,
                                                stylist_explanation: rec.stylist_explanation,
                                                confidence_summary: rec.confidence_summary,
                                                review_summary: rec.review_summary,
                                                review_confidence_summary: rec.review_confidence_summary,
                                                size_recommendation_by_brand_chart: rec.size_recommendation_by_brand_chart,
                                                sizing_confidence_source_label: rec.sizing_confidence_source_label,
                                                availability_summary: rec.availability_summary,
                                                price_change_summary: rec.price_change_summary,
                                                reasons: rec.reasons,
                                            })}
                                            className="mt-1 text-xs font-semibold text-indigo-700 hover:text-indigo-800"
                                        >
                                            View full details
                                        </button>
                                    </article>
                                ))}
                            </div>
                        </>
                    )}
                </section>
            )}

            <div className="flex gap-2 mb-6 flex-wrap">
                {categories.map(cat => (
                    <button
                        key={cat}
                        onClick={() => setFilter(cat)}
                        className={`px-4 py-1.5 rounded-full text-sm font-medium transition-all capitalize border ${filter === cat
                            ? 'bg-indigo-50 text-indigo-700 border-indigo-300'
                            : 'bg-white text-gray-600 hover:text-gray-900 border-gray-200'
                            }`}
                    >
                        {cat}
                    </button>
                ))}
            </div>

            {loading ? (
                <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-4">
                    {Array.from({ length: 10 }).map((_, i) => (
                        <div key={i} className="rounded-2xl overflow-hidden border border-gray-200">
                            <div className="aspect-[3/4] bg-gray-100 animate-pulse" />
                            <div className="p-3 space-y-2">
                                <div className="h-3 bg-gray-100 rounded" />
                                <div className="h-3 bg-gray-100 rounded w-1/2" />
                            </div>
                        </div>
                    ))}
                </div>
            ) : filtered.length === 0 ? (
                <div className="text-center py-20">
                    <Shirt className="w-12 h-12 text-gray-300 mx-auto mb-4" />
                    <p className="text-gray-500">No items found. Upload garments from dashboard.</p>
                </div>
            ) : (
                <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-4">
                    {filtered.map((item, idx) => {
                        const cfg = STATUS_CONFIG[item.status] || STATUS_CONFIG.pending
                        const Icon = cfg.icon
                        return (
                            <div key={`${item.id}-wardrobe-${idx}`} className="rounded-2xl overflow-hidden border border-gray-200 bg-white relative">
                                <div className="relative aspect-[3/4] bg-gray-100">
                                    {item.image_url ? (
                                        <img src={item.image_url} alt={item.category || 'Garment'} className="w-full h-full object-cover" />
                                    ) : (
                                        <div className="w-full h-full flex items-center justify-center">
                                            <Shirt className="w-10 h-10 text-gray-300" />
                                        </div>
                                    )}
                                </div>

                                <div className="p-3">
                                    <p className="text-sm font-medium capitalize truncate">{item.category || 'Unknown'}</p>
                                    {item.color && <p className="text-gray-500 text-xs capitalize mt-0.5">{item.color}</p>}
                                    <div className={`inline-flex items-center gap-1 mt-2 px-2 py-0.5 rounded-full text-xs font-medium border ${cfg.color}`}>
                                        <Icon className={`w-3 h-3 ${item.status === 'processing' ? 'animate-spin' : ''}`} />
                                        {cfg.label}
                                    </div>
                                    <button
                                        type="button"
                                        onClick={() => deleteWardrobeItem(item.id)}
                                        disabled={deletingId === item.id}
                                        className="mt-2 inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-red-200 bg-red-50 text-red-700 text-xs font-semibold hover:bg-red-100 disabled:opacity-50"
                                    >
                                        {deletingId === item.id ? <RefreshCw className="w-3 h-3 animate-spin" /> : <Trash2 className="w-3 h-3" />}
                                        Delete
                                    </button>
                                </div>
                            </div>
                        )
                    })}
                </div>
            )}
            <ProductDetailDrawer item={selectedProduct} onClose={() => setSelectedProduct(null)} />
        </div>
    )
}

export default function WardrobePage() {
    return (
        <Suspense fallback={<div className="p-8 text-center text-gray-500">Loading wardrobe...</div>}>
            <WardrobeContent />
        </Suspense>
    )
}
