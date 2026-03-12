import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { COLORS } from '../theme';

interface Props {
    score: number;
    level: 'High' | 'Medium' | 'Low';
}

export function FitConfidenceMeter({ score, level }: Props) {
    const clamped = Math.max(0, Math.min(100, score));
    const color = level === 'High' ? '#16a34a' : level === 'Medium' ? '#d97706' : '#dc2626';
    return (
        <View style={styles.container}>
            <View style={styles.row}>
                <Text style={styles.label}>Fit Confidence</Text>
                <Text style={[styles.value, { color }]}>{`${level} (${clamped}%)`}</Text>
            </View>
            <View style={styles.track}>
                <View style={[styles.fill, { width: `${clamped}%`, backgroundColor: color }]} />
            </View>
        </View>
    );
}

const styles = StyleSheet.create({
    container: { marginTop: 8 },
    row: { flexDirection: 'row', justifyContent: 'space-between', marginBottom: 4 },
    label: { fontSize: 12, color: COLORS.textMuted, fontWeight: '600' },
    value: { fontSize: 12, fontWeight: '700' },
    track: { height: 8, borderRadius: 999, backgroundColor: COLORS.border, overflow: 'hidden' },
    fill: { height: 8, borderRadius: 999 },
});
