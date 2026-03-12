'use client'

import { useEffect, useState } from 'react'
import Sidebar from '@/components/Sidebar'

export default function AppLayout({ children }: { children: React.ReactNode }) {
    const [collapsed, setCollapsed] = useState(false)

    useEffect(() => {
        const saved = localStorage.getItem('aistylist_sidebar_collapsed')
        if (saved) setCollapsed(saved === 'true')
    }, [])

    const onToggle = () => {
        setCollapsed(prev => {
            const next = !prev
            localStorage.setItem('aistylist_sidebar_collapsed', String(next))
            return next
        })
    }

    return (
        <div className="flex min-h-screen bg-white relative">
            <div className="pointer-events-none absolute inset-0 opacity-80">
                <div className="absolute -top-24 right-0 h-72 w-72 rounded-full bg-cyan-100 blur-3xl" />
                <div className="absolute top-1/3 left-24 h-56 w-56 rounded-full bg-blue-100 blur-3xl" />
                <div className="absolute bottom-8 right-1/3 h-48 w-48 rounded-full bg-slate-100 blur-3xl" />
            </div>
            <Sidebar collapsed={collapsed} onToggle={onToggle} />
            <main className={`relative z-10 flex-1 min-h-screen overflow-y-auto bg-transparent transition-all duration-300 ${collapsed ? 'ml-20' : 'ml-72'}`}>
                {children}
            </main>
        </div>
    )
}
