import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { Canvas, Path, Skia, LinearGradient, vec, Rect } from '@shopify/react-native-skia';
import { AspectDistribution } from '../services/tactileService';

interface TactileBarProps {
    label: string;
    data: AspectDistribution;
    width?: number;
}

const BAR_HEIGHT = 12;
const BAR_RADIUS = 6;
const N_RELIABLE = 20;

// Emoji labels for each aspect
const ASPECT_EMOJI: Record<string, string> = {
    softness: '🧸',
    fabric: '🪡',
    stretch: '🤸',
    durability: '💪',
    fit: '👗',
    sizing: '📏',
};

export function TactileBar({ label, data, width = 260 }: TactileBarProps) {
    const { positive, negative, neutral, n } = data;
    const isReliable = n >= N_RELIABLE;

    // Score: 0-1 (fraction positive)
    const positiveRatio = n > 0 ? positive / n : 0;
    const filledWidth = Math.round(positiveRatio * width);

    // Color: green for positive, red for negative
    const fillColor = positiveRatio >= 0.6
        ? 'rgba(34, 197, 94, 0.9)'   // green-500
        : positiveRatio >= 0.4
            ? 'rgba(234, 179, 8, 0.9)'   // yellow-500
            : 'rgba(239, 68, 68, 0.9)';  // red-500

    // Skia path for stripe pattern (low N)
    const stripeCanvas = isReliable ? null : (() => {
        const path = Skia.Path.Make();
        const spacing = 6;
        for (let x = -BAR_HEIGHT; x < width + BAR_HEIGHT; x += spacing) {
            path.moveTo(x, 0);
            path.lineTo(x + BAR_HEIGHT, BAR_HEIGHT);
        }
        return path;
    })();

    const emoji = ASPECT_EMOJI[label.toLowerCase()] ?? '✨';
    const pct = Math.round(positiveRatio * 100);

    return (
        <View style={styles.container}>
            {/* Label Row */}
            <View style={styles.labelRow}>
                <Text style={styles.label}>{emoji} {label.charAt(0).toUpperCase() + label.slice(1)}</Text>
                <View style={styles.rightRow}>
                    {!isReliable && (
                        <Text style={styles.lowDataBadge}>LOW DATA</Text>
                    )}
                    <Text style={styles.pct}>{pct}%</Text>
                </View>
            </View>

            {/* Progress Track */}
            <View style={[styles.track, { width }]}>
                {/* Filled portion */}
                <View style={[styles.fill, { width: filledWidth, backgroundColor: fillColor, borderRadius: BAR_RADIUS }]} />

                {/* Stripe overlay for low-N */}
                {!isReliable && (
                    <Canvas style={[StyleSheet.absoluteFillObject, { width, height: BAR_HEIGHT }]}>
                        {stripeCanvas && (
                            <Path
                                path={stripeCanvas}
                                color="rgba(255,255,255,0.3)"
                                style="stroke"
                                strokeWidth={2}
                            />
                        )}
                    </Canvas>
                )}
            </View>

            {/* Sample count */}
            <Text style={styles.nLabel}>
                {isReliable ? `Based on ${n} reviews` : `Only ${n} review${n !== 1 ? 's' : ''} — inferred`}
            </Text>
        </View>
    );
}

const styles = StyleSheet.create({
    container: {
        marginBottom: 16,
    },
    labelRow: {
        flexDirection: 'row',
        justifyContent: 'space-between',
        alignItems: 'center',
        marginBottom: 4,
    },
    label: {
        fontSize: 14,
        fontWeight: '600',
        color: '#1f2937',
    },
    rightRow: {
        flexDirection: 'row',
        alignItems: 'center',
        gap: 6,
    },
    pct: {
        fontSize: 13,
        fontWeight: '700',
        color: '#374151',
    },
    lowDataBadge: {
        fontSize: 9,
        fontWeight: '700',
        color: '#92400e',
        backgroundColor: '#fef3c7',
        paddingHorizontal: 5,
        paddingVertical: 2,
        borderRadius: 4,
        overflow: 'hidden',
    },
    track: {
        height: BAR_HEIGHT,
        backgroundColor: '#e5e7eb',
        borderRadius: BAR_RADIUS,
        overflow: 'hidden',
    },
    fill: {
        height: BAR_HEIGHT,
    },
    nLabel: {
        fontSize: 10,
        color: '#9ca3af',
        marginTop: 3,
    },
});
