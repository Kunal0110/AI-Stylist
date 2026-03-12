import React from 'react';
import { View, Text, Image, StyleSheet } from 'react-native';
import { WardrobeItem } from '../types';
import { COLORS } from '../theme';

interface Props {
    baseItem?: WardrobeItem | null;
    targetCategory: string;
}

export function OutfitContextBar({ baseItem, targetCategory }: Props) {
    return (
        <View style={styles.container}>
            {baseItem?.mask_url || baseItem?.image_url ? (
                <Image source={{ uri: baseItem.mask_url || baseItem.image_url }} style={styles.thumb} />
            ) : (
                <View style={[styles.thumb, styles.placeholder]} />
            )}
            <View style={{ flex: 1 }}>
                <Text style={styles.label}>Outfit Context</Text>
                <Text style={styles.value} numberOfLines={1}>
                    {`Matching ${targetCategory} for ${baseItem?.category || 'your item'}`}
                </Text>
            </View>
        </View>
    );
}

const styles = StyleSheet.create({
    container: {
        flexDirection: 'row',
        gap: 10,
        alignItems: 'center',
        backgroundColor: COLORS.surface,
        borderWidth: 1,
        borderColor: COLORS.border,
        borderRadius: 12,
        padding: 10,
    },
    thumb: {
        width: 44,
        height: 44,
        borderRadius: 8,
        backgroundColor: '#e5e7eb',
    },
    placeholder: {
        borderWidth: 1,
        borderColor: '#d1d5db',
        borderStyle: 'dashed',
    },
    label: {
        fontSize: 11,
        textTransform: 'uppercase',
        color: COLORS.accentDark,
        fontWeight: '700',
    },
    value: {
        fontSize: 13,
        color: COLORS.text,
        fontWeight: '600',
        marginTop: 2,
    },
});
