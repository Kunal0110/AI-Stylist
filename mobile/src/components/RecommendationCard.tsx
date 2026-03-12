import React, { useMemo, useState } from 'react';
import {
    View, Text, Image, TouchableOpacity, StyleSheet,
    Modal, Pressable,
} from 'react-native';
import * as Linking from 'expo-linking';
import { Recommendation, ReasonItem } from '../services/recommendationService';
import { UserMeasurement } from '../services/measurementsService';
import { getFitConfidence, getMatchScore, recommendSize } from '../lib/recommendationInsights';
import { FitConfidenceMeter } from './FitConfidenceMeter';
import { SizeRecommendationCard } from './SizeRecommendationCard';
import { RetailSourceStrip } from './RetailSourceStrip';
import { COLORS } from '../theme';

const REASON_ICONS: Record<string, string> = {
    visual_similarity: '🎨',
    category_match: '📂',
    color_match: '🎨',
    return_policy: '🔄',
    size_confidence: '📐',
};

function WhySheet({ reasons, onClose }: { reasons: ReasonItem[]; onClose: () => void }) {
    return (
        <Modal transparent animationType="slide" onRequestClose={onClose}>
            <Pressable style={styles.backdrop} onPress={onClose} />
            <View style={styles.sheet}>
                <View style={styles.sheetHandle} />
                <Text style={styles.sheetTitle}>Why this recommendation?</Text>
                {reasons.map((r, i) => (
                    <View key={i} style={styles.reasonRow}>
                        <Text style={styles.reasonIcon}>{REASON_ICONS[r.type] ?? '✨'}</Text>
                        <View style={styles.reasonText}>
                            <Text style={styles.reasonType}>{r.type.replaceAll('_', ' ')}</Text>
                            <Text style={styles.reasonEvidence}>{r.evidence}</Text>
                        </View>
                    </View>
                ))}
                <TouchableOpacity style={styles.closeBtn} onPress={onClose}>
                    <Text style={styles.closeBtnText}>Got it</Text>
                </TouchableOpacity>
            </View>
        </Modal>
    );
}

interface RecommendationCardProps {
    item: Recommendation;
    measurements: UserMeasurement | null;
    fitPreference?: string | null;
    reuseText?: string;
    onPress?: (item: Recommendation) => void;
}

export function RecommendationCard({
    item,
    measurements,
    fitPreference,
    reuseText,
    onPress,
}: RecommendationCardProps) {
    const [showWhy, setShowWhy] = useState(false);
    const matchScore = getMatchScore(item);
    const fitConfidence = useMemo(() => getFitConfidence(item, measurements), [item, measurements]);
    const size = recommendSize(measurements);

    return (
        <TouchableOpacity
            style={styles.card}
            onPress={() => onPress?.(item)}
            activeOpacity={0.88}
        >
            {item.image_url ? (
                <Image source={{ uri: item.image_url }} style={styles.image} resizeMode="cover" />
            ) : (
                <View style={[styles.image, styles.imagePlaceholder]}>
                    <Text style={styles.placeholderText}>No Image</Text>
                </View>
            )}

            <View style={styles.matchBadge}>
                <Text style={styles.matchText}>{`${matchScore}% match`}</Text>
            </View>

            <View style={styles.content}>
                <Text style={styles.brand} numberOfLines={1}>{item.brand}</Text>
                <Text style={styles.name} numberOfLines={2}>{item.name}</Text>
                {item.price != null && <Text style={styles.price}>{`$${item.price.toFixed(2)}`}</Text>}

                <Text style={styles.reuse}>{reuseText || 'Works with your wardrobe'}</Text>
                <FitConfidenceMeter score={fitConfidence.score} level={fitConfidence.level} />
                <SizeRecommendationCard size={size} fitPreference={fitPreference} />
                <RetailSourceStrip brand={item.brand} price={item.price} />
                {item.source_type === 'live_web' && (
                    <Text style={styles.liveTag}>Live web discovery</Text>
                )}
                {item.fit_note ? <Text style={styles.fitNote}>{item.fit_note}</Text> : null}
                {item.stylist_explanation ? <Text style={styles.stylist}>{item.stylist_explanation}</Text> : null}

                {item.buy_url ? (
                    <TouchableOpacity style={styles.buyBtn} onPress={() => Linking.openURL(item.buy_url!)}>
                        <Text style={styles.buyText}>Open Store</Text>
                    </TouchableOpacity>
                ) : null}

                <TouchableOpacity style={styles.whyBtn} onPress={() => setShowWhy(true)}>
                    <Text style={styles.whyText}>Why this?</Text>
                </TouchableOpacity>
            </View>

            {showWhy && <WhySheet reasons={item.reasons} onClose={() => setShowWhy(false)} />}
        </TouchableOpacity>
    );
}

const styles = StyleSheet.create({
    card: {
        width: '100%',
        backgroundColor: COLORS.surface,
        borderRadius: 14,
        overflow: 'hidden',
        borderWidth: 1,
        borderColor: COLORS.border,
        marginBottom: 14,
    },
    image: { width: '100%', height: 220, backgroundColor: '#f3f4f6' },
    imagePlaceholder: { alignItems: 'center', justifyContent: 'center' },
    placeholderText: { color: '#9ca3af', fontSize: 12 },
    matchBadge: {
        position: 'absolute',
        top: 10,
        right: 10,
        backgroundColor: '#0f172acc',
        paddingHorizontal: 8,
        paddingVertical: 4,
        borderRadius: 999,
    },
    matchText: { color: '#fff', fontSize: 11, fontWeight: '700' },
    content: { padding: 12 },
    brand: { fontSize: 11, color: COLORS.accentDark, fontWeight: '700', textTransform: 'uppercase' },
    name: { fontSize: 15, color: COLORS.text, fontWeight: '700', marginTop: 2 },
    price: { fontSize: 16, color: COLORS.text, fontWeight: '800', marginTop: 6 },
    reuse: { fontSize: 12, color: COLORS.accentDark, fontWeight: '600', marginTop: 6 },
    whyBtn: { marginTop: 10, alignSelf: 'flex-start', backgroundColor: COLORS.accentSoft, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 6 },
    whyText: { fontSize: 12, color: COLORS.accentDark, fontWeight: '700' },
    liveTag: { marginTop: 8, fontSize: 11, color: COLORS.accentDark, fontWeight: '700', textTransform: 'uppercase' },
    fitNote: { marginTop: 4, fontSize: 12, color: COLORS.textMuted },
    stylist: { marginTop: 6, fontSize: 13, color: COLORS.textMuted, fontStyle: 'italic' },
    buyBtn: { marginTop: 8, backgroundColor: COLORS.accent, borderRadius: 8, paddingVertical: 8, alignItems: 'center' },
    buyText: { color: '#fff', fontWeight: '700', fontSize: 12 },
    backdrop: { flex: 1, backgroundColor: 'rgba(0,0,0,0.4)' },
    sheet: {
        backgroundColor: '#fff',
        borderTopLeftRadius: 20,
        borderTopRightRadius: 20,
        padding: 22,
        paddingBottom: 30,
        position: 'absolute',
        bottom: 0,
        width: '100%',
    },
    sheetHandle: { width: 40, height: 4, backgroundColor: '#d1d5db', borderRadius: 999, alignSelf: 'center', marginBottom: 14 },
    sheetTitle: { fontSize: 18, fontWeight: '800', color: '#111827', marginBottom: 12 },
    reasonRow: { flexDirection: 'row', alignItems: 'flex-start', marginBottom: 12 },
    reasonIcon: { fontSize: 18, marginRight: 10, marginTop: 2 },
    reasonText: { flex: 1 },
    reasonType: { fontSize: 12, color: '#374151', fontWeight: '700', textTransform: 'capitalize' },
    reasonEvidence: { fontSize: 13, color: '#6b7280', marginTop: 2 },
    closeBtn: { marginTop: 10, backgroundColor: '#111827', borderRadius: 10, paddingVertical: 12, alignItems: 'center' },
    closeBtnText: { color: '#fff', fontWeight: '700' },
});
