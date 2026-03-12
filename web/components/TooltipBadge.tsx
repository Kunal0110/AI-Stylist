import React, { ReactNode } from 'react'

interface Props {
    tooltip: string | ReactNode
    children: ReactNode
    className?: string
}

function cx(...parts: Array<string | false | null | undefined>) {
    return parts.filter(Boolean).join(' ')
}

export default function TooltipBadge({ tooltip, children, className }: Props) {
    if (!tooltip) {
        return <span className={className}>{children}</span>
    }

    return (
        <span className="group relative inline-flex items-center cursor-help">
            <span className={className}>{children}</span>
            <div className="pointer-events-none absolute bottom-full left-1/2 z-50 mb-2 -translate-x-1/2 whitespace-nowrap rounded bg-slate-800 px-2 py-1 text-xs text-white opacity-0 transition-opacity duration-200 group-hover:opacity-100 dark:bg-slate-700">
                <span className="max-w-[250px] whitespace-pre-wrap block text-center leading-relaxed">
                    {tooltip}
                </span>
                <div className="absolute left-1/2 top-full -mt-[1px] -translate-x-1/2 border-4 border-transparent border-t-slate-800 dark:border-t-slate-700" />
            </div>
        </span>
    )
}
