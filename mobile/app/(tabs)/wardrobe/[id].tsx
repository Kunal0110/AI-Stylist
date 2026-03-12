import { useLocalSearchParams, Stack, useRouter } from 'expo-router';
import { View, Text, Image, ActivityIndicator, ScrollView, Dimensions, TouchableOpacity, Alert } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useJobStatus } from '../../../src/hooks/useJobStatus';
import { ChevronLeft, Trash2 } from 'lucide-react-native';
import { FitCanvas } from '../../../src/features/fit/FitCanvas';
import { TactileBar } from '../../../src/components/TactileBar';
import { TactileService, TactileDistribution } from '../../../src/services/tactileService';
import { useEffect, useState } from 'react';
import { RecommendationService } from '../../../src/services/recommendationService';
import { WardrobeService } from '../../../src/services/wardrobeService';

const { width } = Dimensions.get('window');

const ASPECTS = ['softness', 'fabric', 'stretch', 'durability', 'fit', 'sizing'] as const;

export default function ItemDetail() {
    const { id } = useLocalSearchParams<{ id: string }>();
    const router = useRouter();
    const { data: item, isLoading, error } = useJobStatus(id);
    const [tactile, setTactile] = useState<TactileDistribution | null>(null);
    const [linkedProductId, setLinkedProductId] = useState<string | null>(null);
    const [deleting, setDeleting] = useState(false);

    // Resolve wardrobe item -> product_id using top recommendation, then fetch tactile data.
    useEffect(() => {
        if (item?.status === 'analyzed') {
            RecommendationService.findSimilar(item.id, { limit: 1 })
                .then((rec) => {
                    const pid = rec?.results?.[0]?.product_id;
                    if (pid) setLinkedProductId(pid);
                })
                .catch(() => { });
        }
    }, [item?.status, item?.id]);

    useEffect(() => {
        if (!linkedProductId) return;
        TactileService.getTactileDistribution(linkedProductId).then(setTactile).catch(() => { });
    }, [linkedProductId]);

    if (!id) return <Text>Missing ID</Text>;

    if (isLoading || !item) {
        return (
            <SafeAreaView className="flex-1 bg-white items-center justify-center">
                <ActivityIndicator size="large" />
                <Text className="mt-4 text-gray-500">Loading item...</Text>
            </SafeAreaView>
        );
    }

    const isProcessing = item.status === 'pending' || item.status === 'processing';
    const isFailed = item.status === 'failed';
    const isAnalyzed = item.status === 'analyzed';

    const onDelete = () => {
        Alert.alert(
            'Delete wardrobe item?',
            'This removes the uploaded image and analysis data from your wardrobe.',
            [
                { text: 'Cancel', style: 'cancel' },
                {
                    text: 'Delete',
                    style: 'destructive',
                    onPress: async () => {
                        try {
                            setDeleting(true);
                            await WardrobeService.deleteItem(String(item.id));
                            router.replace('/(tabs)/wardrobe');
                        } catch (e: any) {
                            Alert.alert('Delete failed', e?.message || 'Failed to delete item');
                            setDeleting(false);
                        }
                    }
                }
            ]
        );
    };

    return (
        <SafeAreaView className="flex-1 bg-white" edges={['top']}>
            <Stack.Screen options={{ headerShown: false }} />

            {/* Header */}
            <View className="px-4 py-2 flex-row items-center border-b border-gray-100 pb-4">
                <TouchableOpacity onPress={() => router.back()} className="mr-4">
                    <ChevronLeft color="black" size={28} />
                </TouchableOpacity>
                <Text className="text-xl font-bold flex-1" numberOfLines={1}>
                    {item.category || 'Garment'} Details
                </Text>
                <View className={`px-2 py-1 rounded-full ${isProcessing ? 'bg-yellow-100' : isFailed ? 'bg-red-100' : 'bg-green-100'}`}>
                    <Text className={`text-xs font-bold ${isProcessing ? 'text-yellow-700' : isFailed ? 'text-red-700' : 'text-green-700'}`}>
                        {item.status.toUpperCase()}
                    </Text>
                </View>
                <TouchableOpacity onPress={onDelete} disabled={deleting} className="ml-2 w-9 h-9 rounded-full border border-red-200 bg-red-50 items-center justify-center">
                    {deleting ? <ActivityIndicator size="small" color="#b91c1c" /> : <Trash2 color="#b91c1c" size={16} />}
                </TouchableOpacity>
            </View>

            <ScrollView className="flex-1">
                {/* Main Image / Fit Canvas */}
                <View className="bg-gray-50 border-b border-gray-200">
                    {isAnalyzed && item.landmarks ? (
                        <FitCanvas item={item} width={width} height={width * 1.33} />
                    ) : (
                        <View style={{ width, height: width * 1.33 }} className="items-center justify-center">
                            <Image
                                source={{ uri: item.mask_url || item.image_url }}
                                style={{ width, height: width * 1.33 }}
                                resizeMode="contain"
                            />
                            {isProcessing && (
                                <View className="absolute inset-0 bg-black/40 items-center justify-center">
                                    <ActivityIndicator size="large" color="white" />
                                    <Text className="text-white font-bold mt-4">Analyzing Garment...</Text>
                                    <Text className="text-white/80 text-xs mt-1">Detecting landmarks & measurements</Text>
                                </View>
                            )}
                        </View>
                    )}
                </View>

                <View className="p-4 space-y-6">
                    {/* Error state */}
                    {isFailed && (
                        <View className="bg-red-50 p-4 rounded-lg">
                            <Text className="text-red-800 font-bold">Analysis Failed</Text>
                            <Text className="text-red-600 mt-1">{item.error_message || 'Unknown error occurred'}</Text>
                        </View>
                    )}

                    {/* Fit overlay legend */}
                    {isAnalyzed && (
                        <View className="flex-row space-x-4 bg-gray-50 p-3 rounded-lg">
                            <View className="flex-row items-center">
                                <View className="w-3 h-3 rounded-full bg-red-500 mr-1" />
                                <Text className="text-xs text-gray-600">Garment outline</Text>
                            </View>
                            <View className="flex-row items-center">
                                <View className="w-3 h-3 rounded-full bg-green-500 mr-1" />
                                <Text className="text-xs text-gray-600">Your body fit</Text>
                            </View>
                        </View>
                    )}

                    {/* ─── Sprint 7: Fabric & Feel Section ─── */}
                    <View>
                        <View className="flex-row justify-between items-baseline mb-1">
                            <Text className="text-lg font-bold">Fabric & Feel</Text>
                            {tactile && (
                                <Text className="text-xs text-gray-400">
                                    {tactile.is_reliable ? `${tactile.review_count} reviews` : 'Limited data'}
                                </Text>
                            )}
                        </View>
                        <Text className="text-gray-500 text-sm mb-4">
                            Based on aggregated customer review sentiment
                        </Text>

                        {tactile ? (
                            ASPECTS.map((aspect) => {
                                const data = tactile[aspect];
                                if (!data) return null;
                                return (
                                    <TactileBar
                                        key={aspect}
                                        label={aspect}
                                        data={data}
                                        width={width - 48}
                                    />
                                );
                            })
                        ) : isAnalyzed ? (
                            <View className="bg-gray-50 p-4 rounded-lg items-center">
                                <Text className="text-gray-400 text-sm">No review data yet for this item.</Text>
                            </View>
                        ) : (
                            <View className="bg-gray-50 p-4 rounded-lg items-center">
                                <Text className="text-gray-400 text-sm">Available after analysis completes.</Text>
                            </View>
                        )}
                    </View>

                    {/* Measurements (debug) */}
                    {isAnalyzed && item.landmarks && (
                        <View>
                            <Text className="text-lg font-bold mb-2">Detected Keypoints</Text>
                            <Text className="text-gray-600 mb-2">
                                {Object.keys(item.landmarks?.keypoints || {}).length} points detected
                            </Text>
                            <View className="space-y-2 mt-2">
                                <TouchableOpacity
                                    className="bg-indigo-600 py-4 rounded-lg items-center"
                                    onPress={() => router.push({
                                        pathname: '/(tabs)/wardrobe/recommendations',
                                        params: { id: item.id, name: item.category || 'item' },
                                    })}
                                >
                                    <Text className="text-white font-bold text-base">Find Matching Pieces</Text>
                                </TouchableOpacity>
                                <TouchableOpacity
                                    className="bg-cyan-50 border border-cyan-200 py-4 rounded-lg items-center"
                                    onPress={() => router.push('/(tabs)/try-on')}
                                >
                                    <Text className="text-cyan-700 font-bold text-base">Open Avatar Try-On Studio</Text>
                                </TouchableOpacity>
                            </View>
                            {item.landmarks?.reliability && (
                                <View className="mt-3 bg-cyan-50 border border-cyan-100 rounded-lg p-3">
                                    <Text className="text-cyan-900 font-semibold text-sm">Fit Intelligence Reliability</Text>
                                    <Text className="text-cyan-800 text-xs mt-1">
                                        {Math.round(Number(item.landmarks.reliability) * 100)}% landmark confidence for overlay guidance
                                    </Text>
                                </View>
                            )}
                        </View>
                    )}
                </View>
            </ScrollView>
        </SafeAreaView>
    );
}
