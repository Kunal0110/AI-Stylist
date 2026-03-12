import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { COLORS } from '../theme';

interface Props {
    brand: string;
    price?: number;
}

export function RetailSourceStrip({ brand, price }: Props) {
    return (
        <View style={styles.row}>
            <View style={styles.chip}>
                <Text style={styles.chipText}>{brand}</Text>
            </View>
            {price != null && (
                <View style={[styles.chip, styles.priceChip]}>
                    <Text style={styles.chipText}>{`$${price.toFixed(2)}`}</Text>
                </View>
            )}
            <View style={styles.chip}>
                <Text style={styles.chipText}>Returns</Text>
            </View>
        </View>
    );
}

const styles = StyleSheet.create({
    row: { flexDirection: 'row', gap: 6, marginTop: 8, flexWrap: 'wrap' },
    chip: { backgroundColor: COLORS.surfaceMuted, paddingHorizontal: 8, paddingVertical: 4, borderRadius: 999, borderWidth: 1, borderColor: COLORS.border },
    priceChip: { backgroundColor: '#dcfce7', borderColor: '#bbf7d0' },
    chipText: { fontSize: 11, color: COLORS.textMuted, fontWeight: '700' },
});
