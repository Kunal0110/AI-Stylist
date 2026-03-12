import { useLocalSearchParams, Stack, useRouter } from 'expo-router';
import {
    View, Text, FlatList, ActivityIndicator,
    TouchableOpacity, TextInput, StyleSheet,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useEffect, useMemo, useState } from 'react';
import { ChevronLeft, SlidersHorizontal, X } from 'lucide-react-native';
import { RecommendationService, Recommendation } from '../../../src/services/recommendationService';
import { RecommendationCard } from '../../../src/components/RecommendationCard';
import { OutfitContextBar } from '../../../src/components/OutfitContextBar';
import { WardrobeService } from '../../../src/services/wardrobeService';
import { MeasurementsService, UserMeasurement } from '../../../src/services/measurementsService';
import { WardrobeItem } from '../../../src/types';
import { getReuseText } from '../../../src/lib/recommendationInsights';

const TARGET_OPTIONS = ['tops', 'bottoms', 'footwear', 'accessories'] as const;

export default function RecommendationsScreen() {
    const { id, name } = useLocalSearchParams<{ id: string; name?: string }>();
    const router = useRouter();

    const [results, setResults] = useState<Recommendation[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [showFilters, setShowFilters] = useState(false);
    const [measurements, setMeasurements] = useState<UserMeasurement | null>(null);
    const [baseItem, setBaseItem] = useState<WardrobeItem | null>(null);
    const [fitPreference, setFitPreference] = useState<string>('');
    const [useLiveWeb, setUseLiveWeb] = useState(true);

    const [color, setColor] = useState('');
    const [maxPrice, setMaxPrice] = useState('');
    const [targetCategory, setTargetCategory] = useState<(typeof TARGET_OPTIONS)[number]>('tops');

    const load = async () => {
        if (!id) return;
        setLoading(true);
        setError(null);
        try {
            const res = await RecommendationService.findSimilar(id, {
                color: color || undefined,
                max_price: maxPrice ? parseFloat(maxPrice) : undefined,
                target_category: targetCategory,
                use_live_web: useLiveWeb,
            });
            setResults(res?.results ?? []);
            if (!res || res.results.length === 0) setError('No matching outfit items found.');
        } catch {
            setError('Failed to load recommendations.');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        if (id) {
            WardrobeService.getItem(id).then(setBaseItem).catch(() => { });
        }
        MeasurementsService.getMeasurements().then(setMeasurements).catch(() => { });
        load();
    }, [id]);

    const reuseText = useMemo(() => getReuseText(baseItem?.category), [baseItem?.category]);

    return (
        <SafeAreaView style={{ flex: 1, backgroundColor: '#f8fbff' }} edges={['top']}>
            <Stack.Screen options={{ headerShown: false }} />

            <View style={styles.header}>
                <TouchableOpacity onPress={() => router.back()} style={{ marginRight: 12 }}>
                    <ChevronLeft color={stylesVars.text} size={26} />
                </TouchableOpacity>
                <View style={{ flex: 1 }}>
                    <Text style={styles.headerTitle}>Complete Your Outfit</Text>
                    {name && <Text style={styles.headerSub} numberOfLines={1}>{`From "${name}"`}</Text>}
                </View>
                <TouchableOpacity onPress={() => setShowFilters(f => !f)}>
                    <SlidersHorizontal color={stylesVars.text} size={22} />
                </TouchableOpacity>
            </View>

            <View style={styles.contextWrap}>
                <OutfitContextBar baseItem={baseItem} targetCategory={targetCategory} />
            </View>

            {showFilters && (
                <View style={styles.filterPanel}>
                    <Text style={styles.filterLabel}>Target Category</Text>
                    <View style={styles.optionRow}>
                        {TARGET_OPTIONS.map((c) => (
                            <TouchableOpacity
                                key={c}
                                style={[styles.optionChip, targetCategory === c && styles.optionChipActive]}
                                onPress={() => setTargetCategory(c)}
                            >
                                <Text style={[styles.optionChipText, targetCategory === c && styles.optionChipTextActive]}>
                                    {c}
                                </Text>
                            </TouchableOpacity>
                        ))}
                    </View>

                    <Text style={styles.filterLabel}>Color</Text>
                    <TextInput
                        style={styles.filterInput}
                        placeholder="e.g. blue, black"
                        value={color}
                        onChangeText={setColor}
                        autoCapitalize="none"
                    />
                    <Text style={styles.filterLabel}>Max Price ($)</Text>
                    <TextInput
                        style={styles.filterInput}
                        placeholder="e.g. 100"
                        value={maxPrice}
                        onChangeText={setMaxPrice}
                        keyboardType="numeric"
                    />
                    <Text style={styles.filterLabel}>Fit Preference</Text>
                    <TextInput
                        style={styles.filterInput}
                        placeholder="slim / regular / relaxed"
                        value={fitPreference}
                        onChangeText={setFitPreference}
                        autoCapitalize="none"
                    />
                    <Text style={styles.filterLabel}>Discovery Mode</Text>
                    <View style={styles.optionRow}>
                        <TouchableOpacity
                            style={[styles.optionChip, !useLiveWeb && styles.optionChipActive]}
                            onPress={() => setUseLiveWeb(false)}
                        >
                            <Text style={[styles.optionChipText, !useLiveWeb && styles.optionChipTextActive]}>
                                Catalog only
                            </Text>
                        </TouchableOpacity>
                        <TouchableOpacity
                            style={[styles.optionChip, useLiveWeb && styles.optionChipActive]}
                            onPress={() => setUseLiveWeb(true)}
                        >
                            <Text style={[styles.optionChipText, useLiveWeb && styles.optionChipTextActive]}>
                                Live web + catalog
                            </Text>
                        </TouchableOpacity>
                    </View>

                    <View style={styles.filterActions}>
                        <TouchableOpacity
                            style={styles.filterClearBtn}
                            onPress={() => { setColor(''); setMaxPrice(''); setFitPreference(''); }}
                        >
                            <X size={14} color="#6b7280" />
                            <Text style={styles.filterClearText}>Clear</Text>
                        </TouchableOpacity>
                        <TouchableOpacity style={styles.filterApplyBtn} onPress={load}>
                            <Text style={styles.filterApplyText}>Apply</Text>
                        </TouchableOpacity>
                    </View>
                </View>
            )}

            {loading ? (
                <View style={styles.centered}>
                    <ActivityIndicator size="large" />
                    <Text style={styles.loadingText}>Styling your outfit...</Text>
                </View>
            ) : error ? (
                <View style={styles.centered}>
                    <Text style={styles.errorText}>{error}</Text>
                    <TouchableOpacity style={styles.retryBtn} onPress={load}>
                        <Text style={styles.retryText}>Try Again</Text>
                    </TouchableOpacity>
                </View>
            ) : (
                <FlatList
                    data={results}
                    keyExtractor={(item) => item.source_id}
                    contentContainerStyle={styles.list}
                    renderItem={({ item }) => (
                        <RecommendationCard
                            item={item}
                            measurements={measurements}
                            fitPreference={fitPreference || null}
                            reuseText={reuseText}
                        />
                    )}
                    ListFooterComponent={<Text style={styles.footer}>{`${results.length} match options`}</Text>}
                />
            )}
        </SafeAreaView>
    );
}

const styles = StyleSheet.create({
    header: {
        flexDirection: 'row', alignItems: 'center',
        paddingHorizontal: 16, paddingVertical: 12,
        borderBottomWidth: 1, borderBottomColor: '#e2e8f0',
        backgroundColor: '#ffffffcc',
    },
    headerTitle: { fontSize: 18, fontWeight: '700', color: '#0f172a' },
    headerSub: { fontSize: 12, color: '#64748b', marginTop: 1 },
    contextWrap: { paddingHorizontal: 16, paddingTop: 10 },
    filterPanel: {
        backgroundColor: '#ffffffcc', padding: 16,
        borderBottomWidth: 1, borderBottomColor: '#e2e8f0',
    },
    filterLabel: { fontSize: 12, fontWeight: '600', color: '#475569', marginBottom: 4, marginTop: 8 },
    optionRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    optionChip: { backgroundColor: '#fff', borderWidth: 1, borderColor: '#e2e8f0', borderRadius: 999, paddingHorizontal: 10, paddingVertical: 6 },
    optionChipActive: { backgroundColor: '#ecfeff', borderColor: '#7dd3fc' },
    optionChipText: { fontSize: 12, color: '#475569', fontWeight: '600', textTransform: 'capitalize' },
    optionChipTextActive: { color: '#0369a1' },
    filterInput: {
        backgroundColor: '#fff', borderWidth: 1, borderColor: '#e2e8f0',
        borderRadius: 8, paddingHorizontal: 12, paddingVertical: 8,
        fontSize: 14, color: '#0f172a',
    },
    filterActions: { flexDirection: 'row', justifyContent: 'flex-end', gap: 8, marginTop: 12 },
    filterClearBtn: {
        flexDirection: 'row', alignItems: 'center', gap: 4,
        paddingHorizontal: 12, paddingVertical: 8,
        borderRadius: 8, borderWidth: 1, borderColor: '#d1d5db', backgroundColor: '#fff'
    },
    filterClearText: { fontSize: 13, color: '#475569' },
    filterApplyBtn: {
        backgroundColor: '#0f172a', borderRadius: 8,
        paddingHorizontal: 16, paddingVertical: 8,
    },
    filterApplyText: { color: '#fff', fontWeight: '600', fontSize: 13 },
    centered: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24 },
    loadingText: { marginTop: 12, color: '#475569' },
    errorText: { color: '#ef4444', textAlign: 'center', marginBottom: 12 },
    retryBtn: { backgroundColor: '#0f172a', borderRadius: 10, paddingHorizontal: 20, paddingVertical: 10 },
    retryText: { color: '#fff', fontWeight: '600' },
    list: { padding: 16, paddingTop: 12 },
    footer: { textAlign: 'center', color: '#64748b', fontSize: 12, paddingVertical: 20 },
});

const stylesVars = { text: '#0f172a' };
