'use client'

import { useState } from 'react'
import { apiRequest } from '@/lib/supabase'
import { Loader2, Search } from 'lucide-react'
import ProductDetailDrawer, { ProductDrawerItem } from '@/components/ProductDetailDrawer'
import { FuturisticCardGridSkeleton, FuturisticLoading } from '@/components/FuturisticLoading'

interface Product {
    product_id: string
    name: string
    brand: string
    category?: string
    gender?: string
    price?: number
    currency?: string
    primary_image_url?: string
    source_url?: string
}

export default function SearchPage() {
    const [query, setQuery] = useState('')
    const [results, setResults] = useState<Product[]>([])
    const [loading, setLoading] = useState(false)
    const [searched, setSearched] = useState(false)
    const [selectedProduct, setSelectedProduct] = useState<ProductDrawerItem | null>(null)

    const doSearch = async (e?: React.FormEvent) => {
        e?.preventDefault()
        if (!query.trim()) return
        setLoading(true)
        setSearched(true)
        try {
            const res = await apiRequest(`/api/products?search=${encodeURIComponent(query)}&limit=24`)
            setResults(res.items || [])
        } catch {
            setResults([])
        } finally {
            setLoading(false)
        }
    }

    const openProduct = (product: Product) => {
        setSelectedProduct({
            product_id: product.product_id,
            name: product.name,
            brand: product.brand,
            category: product.category,
            price: product.price,
            currency: product.currency,
            primary_image_url: product.primary_image_url,
            image_url: product.primary_image_url,
            source_url: product.source_url,
            source_type: 'catalog',
        })
    }

    return (
        <div className="p-8 max-w-7xl mx-auto text-gray-900 bg-white min-h-screen">
            <div className="mb-8">
                <h1 className="text-3xl font-bold">Product Search</h1>
                <p className="text-gray-600 mt-1 text-sm">Search across your catalog and open fit-aware buying options.</p>
            </div>

            <form onSubmit={doSearch} className="mb-8">
                <div className="relative max-w-3xl">
                    <Search className="absolute left-4 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
                    <input
                        type="text"
                        value={query}
                        onChange={e => setQuery(e.target.value)}
                        placeholder="Search products, brands, categories..."
                        className="w-full bg-white border border-gray-200 rounded-2xl py-4 pl-12 pr-36 text-gray-900 placeholder-gray-400 focus:outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100 transition-all"
                    />
                    <button
                        type="submit"
                        disabled={loading}
                        className="absolute right-3 top-1/2 -translate-y-1/2 bg-indigo-600 hover:bg-indigo-700 text-white font-semibold px-5 py-2 rounded-xl transition-all disabled:opacity-50 flex items-center gap-2 text-sm"
                    >
                        {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />}
                        Search
                    </button>
                </div>
            </form>

            {loading ? (
                <div className="space-y-4">
                    <FuturisticLoading compact title="Searching the catalog" subtitle={`Looking up products for "${query}" and loading fit-aware details...`} />
                    <FuturisticCardGridSkeleton cards={12} />
                </div>
            ) : searched && results.length === 0 ? (
                <div className="text-center py-20">
                    <Search className="w-12 h-12 text-gray-300 mx-auto mb-4" />
                    <p className="text-gray-500">No results for "{query}"</p>
                </div>
            ) : (
                <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6 gap-4">
                    {results.map((product, i) => (
                        <button
                            key={`${product.product_id ?? 'product'}-${i}`}
                            onClick={() => openProduct(product)}
                            className="rounded-2xl overflow-hidden text-left border border-gray-200 bg-white hover:border-indigo-300 hover:-translate-y-0.5 transition-all"
                        >
                            <div className="aspect-square bg-gray-100 overflow-hidden">
                                {product.primary_image_url ? (
                                    <img
                                        src={product.primary_image_url}
                                        alt={product.name}
                                        className="w-full h-full object-cover"
                                        onError={e => { (e.target as HTMLImageElement).style.display = 'none' }}
                                    />
                                ) : (
                                    <div className="w-full h-full flex items-center justify-center text-3xl text-gray-300">👕</div>
                                )}
                            </div>
                            <div className="p-3">
                                <p className="text-gray-500 text-xs uppercase tracking-wider truncate">{product.brand}</p>
                                <p className="text-gray-900 text-xs font-medium mt-0.5 line-clamp-2 leading-snug">{product.name}</p>
                                {product.price != null && (
                                    <p className="text-gray-900 font-bold text-sm mt-1">${product.price.toFixed(2)}</p>
                                )}
                            </div>
                        </button>
                    ))}
                </div>
            )}

            {!searched && (
                <div className="text-center py-20 text-gray-500">
                    <Search className="w-16 h-16 mx-auto mb-4 opacity-30" />
                    <p>Search to explore catalog products.</p>
                </div>
            )}

            <ProductDetailDrawer item={selectedProduct} onClose={() => setSelectedProduct(null)} />
        </div>
    )
}
