import { Recommendation } from '../services/recommendationService';
import { UserMeasurement } from '../services/measurementsService';

export type FitConfidenceLevel = 'High' | 'Medium' | 'Low';

export function getMatchScore(rec: Recommendation): number {
    return Math.round((rec.similarity_score * 0.7 + rec.rerank_score * 0.3) * 100);
}

export function getFitConfidence(rec: Recommendation, measurements: UserMeasurement | null): { level: FitConfidenceLevel; score: number } {
    const base = getMatchScore(rec);
    const hasCore = !!(measurements?.chest || measurements?.waist || measurements?.hips);
    const hasSizeReason = rec.reasons.some((r) => r.type === 'size_confidence');
    const score = Math.max(0, Math.min(100, base + (hasCore ? 8 : -10) + (hasSizeReason ? 10 : 0)));
    if (score >= 80) return { level: 'High', score };
    if (score >= 60) return { level: 'Medium', score };
    return { level: 'Low', score };
}

export function recommendSize(measurements: UserMeasurement | null): string {
    if (!measurements) return 'M';
    const chest = measurements.chest ?? 95;
    const waist = measurements.waist ?? 80;
    const marker = Math.max(chest, waist + 10);
    if (marker < 90) return 'S';
    if (marker < 102) return 'M';
    if (marker < 112) return 'L';
    return 'XL';
}

export function getReuseText(sourceItemCategory?: string): string {
    if (!sourceItemCategory) return 'Pairs with your wardrobe anchors';
    if (sourceItemCategory.toLowerCase().includes('pant') || sourceItemCategory.toLowerCase().includes('bottom')) {
        return 'Works with your base pants';
    }
    return `Works with your ${sourceItemCategory}`;
}

