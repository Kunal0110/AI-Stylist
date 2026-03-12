'use client'

import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { supabase } from '@/lib/supabase'
import BrandLogo from '@/components/BrandLogo'
import {
    LayoutDashboard, Shirt, Star, Wand2, Ruler, UserCircle2, User, Bug,
    LogOut, ChevronRight, PanelLeftClose, PanelLeftOpen
} from 'lucide-react'

const NAV = [
    { href: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { href: '/wardrobe', label: 'My Wardrobe', icon: Shirt },
    { href: '/outfits', label: 'Outfit Builder', icon: Wand2 },
    { href: '/fit-profile', label: 'Fit Profile', icon: Ruler },
    { href: '/avatar-studio', label: 'Avatar Studio', icon: UserCircle2 },
    { href: '/profile', label: 'Profile', icon: User },
    { href: '/recommendations', label: 'For You', icon: Star },
    { href: '/admin/recommendation-qa', label: 'QA Admin', icon: Bug },
]

interface SidebarProps {
    collapsed: boolean
    onToggle: () => void
}

export default function Sidebar({ collapsed, onToggle }: SidebarProps) {
    const pathname = usePathname()
    const router = useRouter()

    const signOut = async () => {
        await supabase.auth.signOut()
        router.push('/')
    }

    return (
        <aside
            className={`fixed left-0 top-0 h-full border-r border-cyan-900/60 bg-gradient-to-b from-slate-950 via-slate-900 to-cyan-950 text-white flex flex-col z-40 transition-all duration-300 ${collapsed ? 'w-20' : 'w-72'}`}
        >
            <div className="p-4 border-b border-white/10">
                <div className={`flex items-center ${collapsed ? 'justify-center' : 'justify-between'} gap-2`}>
                    <div className="flex items-center gap-3 min-w-0">
                        <BrandLogo compact={collapsed} dark />
                    </div>

                    {!collapsed && (
                        <button
                            onClick={onToggle}
                            className="w-8 h-8 rounded-lg border border-white/10 bg-white/5 hover:bg-white/10 flex items-center justify-center transition-colors"
                            aria-label="Collapse sidebar"
                            title="Collapse sidebar"
                        >
                            <PanelLeftClose className="w-4 h-4 text-cyan-100" />
                        </button>
                    )}
                </div>

                {collapsed && (
                    <button
                        onClick={onToggle}
                        className="mt-3 w-full h-8 rounded-lg border border-white/10 bg-white/5 hover:bg-white/10 flex items-center justify-center transition-colors"
                        aria-label="Expand sidebar"
                        title="Expand sidebar"
                    >
                        <PanelLeftOpen className="w-4 h-4 text-cyan-100" />
                    </button>
                )}
            </div>

            <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
                {!collapsed && (
                    <p className="text-cyan-100/60 text-xs font-semibold uppercase tracking-wider px-3 py-2">Navigation</p>
                )}

                {NAV.map(({ href, label, icon: Icon }) => {
                    const active = pathname === href || pathname.startsWith(href + '/')
                    return (
                        <Link
                            key={href}
                            href={href}
                            title={label}
                            className={`flex items-center ${collapsed ? 'justify-center' : 'gap-3'} px-3 py-2.5 rounded-xl text-sm font-medium transition-all group ${active
                                ? 'bg-cyan-300/10 text-white border border-cyan-300/25 shadow-sm'
                                : 'text-cyan-50/80 hover:text-white hover:bg-white/5'
                                }`}
                        >
                            <Icon className={`w-4.5 h-4.5 ${active ? 'text-cyan-200' : 'text-cyan-100/60 group-hover:text-cyan-100'}`} />
                            {!collapsed && <span>{label}</span>}
                            {!collapsed && active && <ChevronRight className="w-3.5 h-3.5 ml-auto text-cyan-200" />}
                        </Link>
                    )
                })}
            </nav>

            <div className="p-3 border-t border-white/10">
                <button
                    onClick={signOut}
                    title="Sign Out"
                    className={`w-full flex items-center ${collapsed ? 'justify-center' : 'gap-3'} px-3 py-2.5 rounded-xl text-sm font-medium text-cyan-50/80 hover:text-white hover:bg-red-500/15 transition-all`}
                >
                    <LogOut className="w-4 h-4" />
                    {!collapsed && 'Sign Out'}
                </button>
            </div>
        </aside>
    )
}
