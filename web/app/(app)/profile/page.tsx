'use client'

import { type ReactNode, useEffect, useMemo, useState } from 'react'
import { supabase } from '@/lib/supabase'
import { Loader2, Mail, Phone, User, BadgeCheck } from 'lucide-react'
import { FuturisticLoading } from '@/components/FuturisticLoading'

interface ProfileView {
  firstName?: string | null
  lastName?: string | null
  email?: string | null
  phone?: string | null
  gender?: string | null
  createdAt?: string | null
}

export default function ProfilePage() {
  const [loading, setLoading] = useState(true)
  const [profile, setProfile] = useState<ProfileView | null>(null)

  useEffect(() => {
    ;(async () => {
      try {
        const { data, error } = await supabase.auth.getUser()
        if (error) throw error
        const user = data.user
        const meta = (user?.user_metadata || {}) as Record<string, any>
        setProfile({
          firstName: meta.first_name || null,
          lastName: meta.last_name || null,
          email: user?.email || null,
          phone: meta.phone || null,
          gender: meta.gender || null,
          createdAt: user?.created_at || null,
        })
      } catch {
        setProfile(null)
      } finally {
        setLoading(false)
      }
    })()
  }, [])

  const fullName = useMemo(() => {
    const f = profile?.firstName?.trim() || ''
    const l = profile?.lastName?.trim() || ''
    return [f, l].filter(Boolean).join(' ') || 'Not provided'
  }, [profile?.firstName, profile?.lastName])

  return (
    <div className="p-6 md:p-8 max-w-5xl mx-auto min-h-screen">
      <div className="mb-6">
        <p className="text-xs uppercase tracking-[0.18em] text-slate-500 font-semibold">Account</p>
        <h1 className="text-3xl font-bold mt-2">Profile</h1>
        <p className="text-slate-600 mt-2 text-sm">View your account details used for personalized recommendations and fit-aware catalog defaults.</p>
      </div>

      {loading ? (
        <FuturisticLoading compact title="Loading profile" subtitle="Fetching your account, contact details, and personalization defaults..." />
      ) : (
        <div className="grid lg:grid-cols-[1.1fr_0.9fr] gap-5">
          <section className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-5">
            <div className="flex items-center gap-3 mb-4">
              <div className="w-12 h-12 rounded-2xl bg-cyan-50 border border-cyan-100 flex items-center justify-center">
                <User className="w-5 h-5 text-cyan-700" />
              </div>
              <div>
                <p className="text-sm text-slate-500">Account Holder</p>
                <h2 className="text-xl font-bold text-slate-900">{fullName}</h2>
              </div>
            </div>

            <div className="space-y-3">
              <Row icon={<Mail className="w-4 h-4 text-cyan-700" />} label="Email" value={profile?.email || 'Not provided'} />
              <Row icon={<Phone className="w-4 h-4 text-cyan-700" />} label="Mobile Number" value={profile?.phone || 'Not provided (optional)'} />
              <Row icon={<BadgeCheck className="w-4 h-4 text-cyan-700" />} label="Gender Preference" value={profile?.gender ? String(profile.gender).toLowerCase() : 'Not provided'} />
              <Row label="Member Since" value={profile?.createdAt ? new Date(profile.createdAt).toLocaleString() : 'Unavailable'} />
            </div>
          </section>

          <section className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-5 h-fit">
            <h2 className="text-lg font-semibold mb-3">How We Use This</h2>
            <ul className="space-y-2 text-sm text-slate-600">
              <li>Gender preference defaults category browsing and recommendations to your profile selection plus unisex items.</li>
              <li>Email is your primary login and account recovery identity.</li>
              <li>Mobile number is optional and is shown here for profile completeness only.</li>
            </ul>
            <div className="mt-4 rounded-2xl border border-cyan-100 bg-cyan-50 p-4 text-sm text-cyan-900">
              To change these details later, update Supabase auth metadata from a future profile edit flow (can be added next).
            </div>
          </section>
        </div>
      )}
    </div>
  )
}

function Row({ label, value, icon }: { label: string; value: string; icon?: ReactNode }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-3 flex items-start gap-3">
      <div className="w-8 h-8 rounded-xl bg-slate-50 border border-slate-100 flex items-center justify-center shrink-0">
        {icon || <span className="w-1.5 h-1.5 rounded-full bg-slate-400" />}
      </div>
      <div className="min-w-0">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</p>
        <p className="text-sm text-slate-900 mt-1 break-all">{value}</p>
      </div>
    </div>
  )
}
