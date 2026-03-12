'use client'

import { useState } from 'react'
import { Sparkles } from 'lucide-react'

interface BrandLogoProps {
  compact?: boolean
  dark?: boolean
  className?: string
}

export default function BrandLogo({ compact = false, dark = false, className = '' }: BrandLogoProps) {
  const logoCandidates = ['/fitfinder-logo.png', '/fitfinder-logo.jpg', '/fitfinder-logo.jpeg', '/fitfinder-logo.webp']
  const [imgIndex, setImgIndex] = useState(0)
  const textPrimary = dark ? 'text-white' : 'text-slate-900'
  const textSecondary = dark ? 'text-cyan-100/80' : 'text-slate-500'

  if (imgIndex < logoCandidates.length) {
    return (
      <div className={`flex items-center ${compact ? 'justify-center' : 'gap-3'} ${className}`}>
        <img
          src={logoCandidates[imgIndex]}
          alt="FitFinder"
          onError={() => setImgIndex((i) => i + 1)}
          className={compact ? 'h-10 w-10 object-contain rounded-xl bg-white/10 p-1' : 'h-12 w-auto max-w-[220px] object-contain rounded-lg bg-white/5 px-1'}
        />
        {!compact && (
          <div className="min-w-0">
            <p className={`${textPrimary} font-bold text-sm`}>FitFinder</p>
            <p className={`${textSecondary} text-xs`}>Smart Style, Custom Fit</p>
          </div>
        )}
      </div>
    )
  }

  return (
    <div className={`flex items-center ${compact ? 'justify-center' : 'gap-3'} ${className}`}>
      <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-300 to-blue-500 flex items-center justify-center shadow-lg shadow-cyan-500/25">
        <Sparkles className="w-5 h-5 text-white" />
      </div>
      {!compact && (
        <div className="min-w-0">
          <p className={`${textPrimary} font-bold text-sm`}>FitFinder</p>
          <p className={`${textSecondary} text-xs`}>Smart Style, Custom Fit</p>
        </div>
      )}
    </div>
  )
}
