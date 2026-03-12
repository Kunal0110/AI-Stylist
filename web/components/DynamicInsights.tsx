'use client'

import { Sparkles, Info } from 'lucide-react'

interface Props {
    items: Array<any>
    className?: string
    compact?: boolean
}

function cx(...parts: Array<string | false | null | undefined>) {
    return parts.filter(Boolean).join(' ')
}

export default function DynamicInsights({ items, className, compact = true }: Props) {
    if (!items || items.length === 0) return null

    // Calculate Insights
    let finalSaleCount = 0
    let highFitCount = 0
    let lowFitCount = 0
    let easyReturnsCount = 0

    items.forEach((item) => {
        const summ = item.confidence_summary || {}

        if (summ.return_flexibility_label === 'Final sale risk') finalSaleCount++
        if (summ.return_flexibility_label === 'Easy returns') easyReturnsCount++

        if (summ.fit_confidence_label === 'High') highFitCount++
        if (summ.fit_confidence_label === 'Low') lowFitCount++
    })

    // Deterministically select the most interesting insight based on priority
    let icon = <Sparkles className="w-4 h-4 text-indigo-500 mt-0.5 flex-shrink-0" />
    let insightText = ''

    if (finalSaleCount >= 2) {
        icon = <Info className="w-4 h-4 text-amber-500 mt-0.5 flex-shrink-0" />
        insightText = `${finalSaleCount} of these recommendations carry final sale risks. Double-check your size profile before purchasing.`
    } else if (lowFitCount >= 3) {
        icon = <Info className="w-4 h-4 text-amber-500 mt-0.5 flex-shrink-0" />
        insightText = `Fit confidence is low for several items here. We recommend sticking to brands you already own.`
    } else if (highFitCount > 0 && highFitCount >= Math.floor(items.length / 2)) {
        insightText = `We have highly accurate fit data mapping for ${highFitCount} of these items based on your stated measurement profile.`
    } else if (easyReturnsCount >= Math.floor(items.length / 2)) {
        insightText = `The majority of these recommendations feature easy or free return policies, making them safe to try.`
    } else {
        insightText = `These items were curated matching your specific styling logic, availability filters, and fit preferences.`
    }

    return (
        <div className={cx('rounded-2xl border border-indigo-100 bg-indigo-50/50 flex items-start gap-3', compact ? 'p-3' : 'p-4', className)}>
            {icon}
            <div>
                <p className="text-[11px] uppercase tracking-[0.16em] text-indigo-600/70 font-semibold mb-1">AI Insight</p>
                <p className="text-sm font-medium text-slate-700 leading-snug">{insightText}</p>
            </div>
        </div>
    )
}
