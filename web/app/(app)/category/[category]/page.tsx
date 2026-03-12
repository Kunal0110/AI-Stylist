'use client'

import { useEffect, useMemo, useState } from 'react'
import { useParams, useRouter } from 'next/navigation'
import { apiRequest } from '@/lib/supabase'
import { Loader2, Search, Shirt, Sparkles } from 'lucide-react'
import { DEFAULT_CATEGORIES } from '@/lib/categories'
import ProductDetailDrawer, { ProductDrawerItem } from '@/components/ProductDetailDrawer'
import { FuturisticCardGridSkeleton, FuturisticLoading } from '@/components/FuturisticLoading'

interface CategoryProduct {
    product_id: string
    name: string
    brand: string
    category?: string
    price?: number
    source_url?: string
    buy_url?: string
    primary_image_url?: string
    source_type?: 'catalog' | 'live_web' | string
    data_embedding?: number[]
    image_embedding?: number[]
}

const FALLBACK_CATEGORIES = DEFAULT_CATEGORIES

export default function CategoryPage() {
    const router = useRouter()
    const params = useParams<{ category: string }>()
    const category = decodeURIComponent((params?.category || '').toLowerCase())

    const [brand, setBrand] = useState('')
    const [query, setQuery] = useState('')
    const [gender, setGender] = useState<'all' | 'male' | 'female' | 'unisex'>('all')
    const [categorySearch, setCategorySearch] = useState('')
    const [categoryOptions, setCategoryOptions] = useState<string[]>(FALLBACK_CATEGORIES)
    const [items, setItems] = useState<CategoryProduct[]>([])
    const [loading, setLoading] = useState(true)
    const [selectedProduct, setSelectedProduct] = useState<ProductDrawerItem | null>(null)

    const load = async (opts?: { brand?: string; query?: string; gender?: string }) => {
        if (!category) return
        setLoading(true)
        try {
            const p = new URLSearchParams()
            p.set('limit', '40')
            p.set('use_live_web', 'true')
            if (opts?.brand) p.set('brand', opts.brand)
            if (opts?.query) p.set('query', opts.query)
            if (opts?.gender && opts.gender !== 'all') p.set('gender', opts.gender)
            const res = await apiRequest(`/api/products/by-category/${encodeURIComponent(category)}?${p.toString()}`)
            setItems(res.items || [])
        } catch {
            setItems([])
        } finally {
            setLoading(false)
        }
    }

    useEffect(() => {
        setBrand('')
        setQuery('')
        setGender('all')
        load()
    }, [category])

    useEffect(() => {
        const loadCategoryOptions = async () => {
            try {
                const res = await apiRequest('/api/products/meta/categories?limit=3000')
                const rawCategories = (res.categories || []) as string[]
                const fromDb = Array.from(new Set(rawCategories.map((c: string) => c.trim().toLowerCase()).filter(Boolean)))
                if (fromDb.length > 0) {
                    const merged = Array.from(new Set([...fromDb, ...FALLBACK_CATEGORIES]))
                    setCategoryOptions(merged)
                }
            } catch {
                setCategoryOptions(FALLBACK_CATEGORIES)
            }
        }
        loadCategoryOptions()
    }, [])

    const onSearchBrand = (e: React.FormEvent) => {
        e.preventDefault()
        load({ brand: brand.trim(), query: query.trim(), gender })
    }

    const hasLive = useMemo(() => items.some(i => i.source_type === 'live_web'), [items])
    const filteredCategories = useMemo(() => {
        const q = categorySearch.trim().toLowerCase()
        if (!q) return categoryOptions
        return categoryOptions.filter(c => c.includes(q))
    }, [categoryOptions, categorySearch])

    const goToCategory = (next: string) => {
        const normalized = next.trim().toLowerCase()
        if (!normalized || normalized === category) return
        router.push(`/category/${encodeURIComponent(normalized)}`)
    }

    const openProduct = (product: CategoryProduct) => {
        setSelectedProduct({
            product_id: product.product_id,
            name: product.name,
            brand: product.brand,
            category: product.category,
            price: product.price,
            primary_image_url: product.primary_image_url,
            image_url: product.primary_image_url,
            source_url: product.source_url,
            buy_url: product.buy_url,
            source_type: product.source_type,
        })
    }

    return (
        <div className="p-8 max-w-7xl mx-auto text-gray-900 bg-white min-h-screen">
            <div className="mb-7">
                <p className="text-xs uppercase tracking-[0.2em] text-gray-500 font-semibold">Category</p>
                <h1 className="text-3xl font-bold capitalize mt-1">{category || 'Catalog'}</h1>
                <p className="text-sm text-gray-600 mt-2">
                    Browse this clothing type and optionally pull specific-brand inventory with live RAG retrieval.
                </p>
            </div>

            <section className="rounded-3xl border border-gray-200 bg-white p-5 mb-6">
                <div className="mb-5">
                    <p className="text-sm font-medium text-gray-700 mb-2">Switch Category</p>
                    <div className="grid md:grid-cols-[1fr_auto] gap-3 mb-3">
                        <div className="relative">
                            <Search className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                            <input
                                value={categorySearch}
                                onChange={e => setCategorySearch(e.target.value)}
                                placeholder="Find another category..."
                                className="w-full border border-gray-200 rounded-xl py-2.5 pl-9 pr-3 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-200"
                            />
                        </div>
                        <button
                            type="button"
                            onClick={() => goToCategory(categorySearch)}
                            className="px-5 py-2.5 rounded-xl border border-gray-200 text-gray-700 text-sm font-semibold hover:bg-gray-50"
                        >
                            Open Category
                        </button>
                    </div>
                    <div className="flex flex-wrap gap-2">
                        {filteredCategories.slice(0, 14).map(c => (
                            <button
                                key={c}
                                type="button"
                                onClick={() => goToCategory(c)}
                                className={`px-3 py-1.5 rounded-full border text-sm capitalize transition-colors ${c === category
                                    ? 'border-indigo-500 bg-indigo-50 text-indigo-700'
                                    : 'border-gray-200 bg-white hover:bg-gray-50'
                                    }`}
                            >
                                {c}
                            </button>
                        ))}
                    </div>
                </div>

                <form onSubmit={onSearchBrand} className="grid md:grid-cols-[1fr_1fr_auto] gap-3">
                    <div className="relative">
                        <Search className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                        <input
                            value={brand}
                            onChange={e => setBrand(e.target.value)}
                            placeholder="Brand (e.g., zara, uniqlo, mango)"
                            className="w-full border border-gray-200 rounded-xl py-2.5 pl-9 pr-3 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-200"
                        />
                    </div>
                    <input
                        value={query}
                        onChange={e => setQuery(e.target.value)}
                        placeholder="Optional query (linen, oversized, slim fit...)"
                        className="w-full border border-gray-200 rounded-xl py-2.5 px-3 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-200"
                    />
                    <div className="flex gap-2">
                        <select
                            value={gender}
                            onChange={e => setGender(e.target.value as 'all' | 'male' | 'female' | 'unisex')}
                            className="border border-gray-200 rounded-xl py-2.5 px-3 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-200 bg-white"
                        >
                            <option value="all">All</option>
                            <option value="male">Male</option>
                            <option value="female">Female</option>
                            <option value="unisex">Unisex</option>
                        </select>
                        <button
                            type="submit"
                            className="px-5 py-2.5 rounded-xl bg-indigo-600 text-white text-sm font-semibold hover:bg-indigo-700"
                        >
                            Search
                        </button>
                    </div>
                </form>
                <p className="mt-3 text-xs text-gray-500">
                    Brand search uses live retrieval with normalization + on-the-fly embeddings, then caches results for reuse.
                </p>
                {hasLive && (
                    <p className="mt-1 text-xs text-indigo-700 inline-flex items-center gap-1">
                        <Sparkles className="w-3.5 h-3.5" /> Live cached candidates are included below.
                    </p>
                )}
            </section>

            {loading ? (
                <div className="space-y-4">
                    <FuturisticLoading compact title={`Loading ${category || 'category'} picks`} subtitle="Fetching catalog and live-cached options for this clothing type..." />
                    <FuturisticCardGridSkeleton cards={10} />
                </div>
            ) : items.length === 0 ? (
                <div className="text-center py-20">
                    <Shirt className="w-12 h-12 text-gray-300 mx-auto mb-4" />
                    <p className="text-gray-500">No products found for this category and filters.</p>
                </div>
            ) : (
                <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-4">
                    {items.map((item, idx) => (
                        <button
                            key={`${item.product_id || 'product'}-${item.source_type || 'catalog'}-${idx}`}
                            onClick={() => openProduct(item)}
                            className="rounded-2xl overflow-hidden border border-gray-200 bg-white text-left hover:border-indigo-300 transition-colors"
                        >
                            <div className="relative aspect-[3/4] bg-gray-100 overflow-hidden">
                                {item.primary_image_url ? (
                                    <img src={item.primary_image_url} alt={item.name} className="w-full h-full object-cover" />
                                ) : (
                                    <div className="w-full h-full flex items-center justify-center text-gray-300">
                                        <Shirt className="w-8 h-8" />
                                    </div>
                                )}
                                <div className={`absolute left-2 top-2 px-2 py-0.5 rounded-lg text-[10px] font-semibold border ${item.source_type === 'live_web'
                                    ? 'bg-indigo-50 border-indigo-200 text-indigo-700'
                                    : 'bg-white/90 border-gray-200 text-gray-700'
                                    }`}>
                                    {item.source_type === 'live_web' ? 'LIVE RAG' : 'CATALOG'}
                                </div>
                            </div>
                            <div className="p-3">
                                <p className="text-xs text-gray-500 uppercase tracking-wider truncate">{item.brand}</p>
                                <p className="text-sm font-semibold text-gray-900 line-clamp-2 mt-0.5">{item.name}</p>
                                {item.price != null && <p className="text-sm font-bold mt-1">${item.price.toFixed(2)}</p>}
                            </div>
                        </button>
                    ))}
                </div>
            )}

            <ProductDetailDrawer item={selectedProduct} onClose={() => setSelectedProduct(null)} />
        </div>
    )
}
