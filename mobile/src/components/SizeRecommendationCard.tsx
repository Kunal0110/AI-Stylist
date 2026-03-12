import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { COLORS } from '../theme';

interface Props {
    size: string;
    fitPreference?: string | null;
}

export function SizeRecommendationCard({ size, fitPreference }: Props) {
    return (
        <View style={styles.container}>
            <Text style={styles.heading}>Recommended Size</Text>
            <Text style={styles.size}>{size}</Text>
            <Text style={styles.caption}>
                {fitPreference
                    ? `Tuned for your ${fitPreference} fit preference`
                    : 'Based on your current body measurements'}
            </Text>
        </View>
    );
}

const styles = StyleSheet.create({
    container: { backgroundColor: COLORS.surfaceMuted, borderRadius: 10, padding: 10, marginTop: 8, borderWidth: 1, borderColor: COLORS.border },
    heading: { fontSize: 12, color: COLORS.accentDark, fontWeight: '700', textTransform: 'uppercase' },
    size: { fontSize: 24, color: COLORS.text, fontWeight: '800', marginTop: 2 },
    caption: { fontSize: 12, color: COLORS.textMuted, marginTop: 2 },
});
