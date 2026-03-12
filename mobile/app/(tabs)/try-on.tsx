import { useEffect, useMemo, useState } from 'react';
import { View, Text, StyleSheet, TouchableOpacity, Image, FlatList, Dimensions, ActivityIndicator, TextInput } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { ExperienceService } from '../../src/services/experienceService';
import { WardrobeService } from '../../src/services/wardrobeService';
import { WardrobeItem } from '../../src/types';
import { COLORS } from '../../src/theme';

const { width } = Dimensions.get('window');
const TARGETS = ['tops', 'bottoms', 'outerwear', 'footwear'] as const;

function AvatarSilhouette({ dimensions }: { dimensions?: Record<string, number> }) {
  const chestScale = Math.max(0.75, Math.min(1.25, (dimensions?.chest || 95) / 95));
  const waistScale = Math.max(0.75, Math.min(1.25, (dimensions?.waist || 80) / 80));
  const hipsScale = Math.max(0.75, Math.min(1.25, (dimensions?.hips || 95) / 95));
  return (
    <View style={styles.avatarWrap}>
      <View style={styles.head} />
      <View style={[styles.torso, { transform: [{ scaleX: chestScale }] }]} />
      <View style={[styles.waist, { transform: [{ scaleX: waistScale }] }]} />
      <View style={[styles.hips, { transform: [{ scaleX: hipsScale }] }]} />
      <Text style={styles.avatarHint}>2D avatar baseline</Text>
    </View>
  );
}

export default function TryOnScreen() {
  const [baseItem, setBaseItem] = useState<WardrobeItem | null>(null);
  const [wardrobe, setWardrobe] = useState<WardrobeItem[]>([]);
  const [avatar, setAvatar] = useState<any>(null);
  const [candidates, setCandidates] = useState<any[]>([]);
  const [active, setActive] = useState<any | null>(null);
  const [targetCategory, setTargetCategory] = useState<(typeof TARGETS)[number]>('tops');
  const [occasion, setOccasion] = useState('');
  const [recommendationGoalPrompt, setRecommendationGoalPrompt] = useState('');
  const [uploadTypeHint, setUploadTypeHint] = useState('');
  const [loading, setLoading] = useState(true);
  const [appliedIntent, setAppliedIntent] = useState<any | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const [avatarRes, items] = await Promise.all([
          ExperienceService.getAvatarProfile().catch(() => null),
          WardrobeService.getItems().catch(() => [] as WardrobeItem[]),
        ]);
        setAvatar(avatarRes?.avatar_profile || null);
        const analyzed = items.filter((i) => i.status === 'analyzed' || i.status === 'completed');
        setWardrobe(analyzed);
        setBaseItem(analyzed[0] || null);
        if (analyzed[0]?.category) setUploadTypeHint(analyzed[0].category || '');
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const runBuilder = async (itemId?: string, nextTarget?: string) => {
    const id = itemId || baseItem?.id;
    if (!id) return;
    setLoading(true);
    try {
      const res = await ExperienceService.buildOutfit({
        base_item_id: id,
        target_category: nextTarget || targetCategory,
        occasion: occasion || null,
        recommendation_goal_prompt: recommendationGoalPrompt || null,
        upload_type_hint: uploadTypeHint || baseItem?.category || null,
        use_live_web: true,
        limit: 10,
      });
      const rows = res?.items || [];
      setCandidates(rows);
      setActive(rows[0] || null);
      setAppliedIntent(res?.applied_intent || null);
    } catch (e) {
      console.warn('Try-on outfit builder failed', e);
      setCandidates([]);
      setActive(null);
      setAppliedIntent(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (baseItem?.id) runBuilder(baseItem.id, targetCategory);
  }, [baseItem?.id, targetCategory]);

  useEffect(() => {
    if (baseItem?.category) setUploadTypeHint(baseItem.category);
  }, [baseItem?.id, baseItem?.category]);

  const overlayLabel = useMemo(() => active?.name || 'Select a product to preview', [active?.name]);
  const avatarDimensions = avatar?.dimensions || avatar?.dimensions_override || {};

  return (
    <SafeAreaView style={styles.container} edges={['top']}>
      <View style={styles.glowA} />
      <View style={styles.header}>
        <View>
          <Text style={styles.title}>Avatar Studio</Text>
          <Text style={styles.subtitle}>Swipe recommended pieces over your wardrobe item</Text>
        </View>
      </View>

      <View style={styles.controls}>
        <FlatList
          horizontal
          data={TARGETS as readonly string[]}
          keyExtractor={(i) => i}
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={{ gap: 8 }}
          renderItem={({ item }) => (
            <TouchableOpacity style={[styles.chip, targetCategory === item && styles.chipActive]} onPress={() => setTargetCategory(item as any)}>
              <Text style={[styles.chipText, targetCategory === item && styles.chipTextActive]}>{item}</Text>
            </TouchableOpacity>
          )}
        />
        <TextInput
          value={occasion}
          onChangeText={setOccasion}
          placeholder="Occasion (optional)"
          placeholderTextColor="#94a3b8"
          style={styles.occasionInput}
          onSubmitEditing={() => runBuilder()}
        />
        <TextInput
          value={recommendationGoalPrompt}
          onChangeText={setRecommendationGoalPrompt}
          placeholder="What do you want from recommendations? (e.g. office shirts under $90)"
          placeholderTextColor="#94a3b8"
          style={styles.occasionInput}
          onSubmitEditing={() => runBuilder()}
        />
        <TextInput
          value={uploadTypeHint}
          onChangeText={setUploadTypeHint}
          placeholder="Base item type hint (pants, jeans...)"
          placeholderTextColor="#94a3b8"
          style={styles.occasionInput}
        />
      </View>

      <FlatList
        horizontal
        data={wardrobe}
        keyExtractor={(i) => i.id}
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={styles.baseList}
        renderItem={({ item }) => (
          <TouchableOpacity style={[styles.baseItem, baseItem?.id === item.id && styles.baseItemActive]} onPress={() => setBaseItem(item)}>
            <Image source={{ uri: item.mask_url || item.image_url }} style={styles.baseImage} />
            <Text style={styles.baseLabel} numberOfLines={1}>{item.category || 'item'}</Text>
          </TouchableOpacity>
        )}
        ListEmptyComponent={<Text style={styles.empty}>Upload and analyze a wardrobe item to enable avatar outfit previews.</Text>}
      />

      <View style={styles.stage}>
        <AvatarSilhouette dimensions={avatarDimensions} />
        {baseItem?.mask_url || baseItem?.image_url ? <Image source={{ uri: baseItem?.mask_url || baseItem?.image_url }} style={styles.baseOverlay} resizeMode="contain" /> : null}
        {active?.image_url ? <Image source={{ uri: active.image_url }} style={styles.topOverlay} resizeMode="contain" /> : null}
        {loading && (
          <View style={styles.loadingOverlay}>
            <ActivityIndicator color={COLORS.accentDark} />
            <Text style={styles.loadingText}>Generating fit-aware outfit options…</Text>
          </View>
        )}
      </View>
      <Text style={styles.overlayText} numberOfLines={1}>{overlayLabel}</Text>
      {active?.size_recommendation && (
        <Text style={styles.fitMeta}>
          Suggested size {active.size_recommendation.recommended_size} • {Math.round((active.size_recommendation.confidence || 0) * 100)}% confidence • {active.size_recommendation.fit_preference} fit pref
        </Text>
      )}
      {appliedIntent && (
        <Text style={styles.fitMeta}>
          Intent: {appliedIntent.target_category || targetCategory}{appliedIntent.occasion ? ` • ${appliedIntent.occasion}` : ''}{appliedIntent.max_price ? ` • $${appliedIntent.max_price}` : ''}
        </Text>
      )}

      <FlatList
        horizontal
        data={candidates}
        keyExtractor={(i, idx) => `${i.source_id || i.product_id || 'cand'}-${idx}`}
        contentContainerStyle={styles.swipeList}
        showsHorizontalScrollIndicator={false}
        renderItem={({ item }) => (
          <TouchableOpacity style={[styles.swipeCard, active?.source_id === item.source_id && styles.swipeCardActive]} onPress={() => setActive(item)}>
            <Image source={{ uri: item.image_url }} style={styles.swipeImage} resizeMode="cover" />
            <Text style={styles.swipeBrand} numberOfLines={1}>{item.brand}</Text>
            <Text style={styles.swipeName} numberOfLines={2}>{item.name}</Text>
          </TouchableOpacity>
        )}
        ListEmptyComponent={!loading ? <Text style={styles.empty}>No recommendations yet for this wardrobe item and target category.</Text> : null}
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f8fbff' },
  glowA: { position: 'absolute', top: -100, right: -100, width: 260, height: 260, borderRadius: 130, backgroundColor: '#bae6fd55' },
  header: { paddingHorizontal: 16, paddingTop: 10 },
  title: { fontSize: 22, fontWeight: '800', color: COLORS.text },
  subtitle: { fontSize: 13, color: COLORS.textMuted, marginTop: 2 },
  controls: { paddingHorizontal: 16, marginTop: 10, gap: 10 },
  chip: { borderRadius: 999, borderWidth: 1, borderColor: COLORS.border, backgroundColor: COLORS.surface, paddingHorizontal: 10, paddingVertical: 6 },
  chipActive: { borderColor: '#7dd3fc', backgroundColor: '#ecfeff' },
  chipText: { fontSize: 12, color: COLORS.textMuted, fontWeight: '700', textTransform: 'capitalize' },
  chipTextActive: { color: COLORS.accentDark },
  occasionInput: { borderRadius: 12, borderWidth: 1, borderColor: COLORS.border, backgroundColor: '#fff', paddingHorizontal: 12, paddingVertical: 10, color: COLORS.text },
  baseList: { paddingHorizontal: 16, paddingTop: 10, gap: 10 },
  baseItem: { width: 86, borderRadius: 12, borderWidth: 1, borderColor: COLORS.border, padding: 6, backgroundColor: COLORS.surface },
  baseItemActive: { borderColor: COLORS.accent, backgroundColor: COLORS.accentSoft },
  baseImage: { width: 72, height: 90, borderRadius: 8, backgroundColor: '#f3f4f6' },
  baseLabel: { marginTop: 6, fontSize: 11, color: COLORS.textMuted, textTransform: 'capitalize', fontWeight: '600' },
  stage: { marginTop: 12, marginHorizontal: 16, height: width * 1.05, borderRadius: 14, borderWidth: 1, borderColor: COLORS.border, backgroundColor: '#fff', alignItems: 'center', justifyContent: 'center', overflow: 'hidden' },
  avatarWrap: { alignItems: 'center', justifyContent: 'center', position: 'absolute' },
  head: { width: 42, height: 42, borderRadius: 21, backgroundColor: '#d1d5db', marginBottom: 8 },
  torso: { width: 150, height: 150, borderRadius: 20, backgroundColor: '#e5e7eb' },
  waist: { width: 118, height: 60, borderRadius: 18, backgroundColor: '#d1d5db', marginTop: 4 },
  hips: { width: 132, height: 75, borderRadius: 18, backgroundColor: '#e5e7eb', marginTop: 4 },
  avatarHint: { fontSize: 11, color: COLORS.textMuted, marginTop: 8 },
  baseOverlay: { position: 'absolute', width: '84%', height: '84%', opacity: 0.72 },
  topOverlay: { position: 'absolute', width: '72%', height: '72%' },
  loadingOverlay: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, backgroundColor: '#ffffffcc', alignItems: 'center', justifyContent: 'center' },
  loadingText: { marginTop: 8, color: COLORS.textMuted, fontSize: 12 },
  overlayText: { marginTop: 8, textAlign: 'center', color: COLORS.text, fontWeight: '700', paddingHorizontal: 16 },
  fitMeta: { textAlign: 'center', color: COLORS.textMuted, fontSize: 11, paddingHorizontal: 16, marginTop: 2 },
  swipeList: { paddingHorizontal: 16, paddingVertical: 14, gap: 10 },
  swipeCard: { width: 112, borderWidth: 1, borderColor: COLORS.border, borderRadius: 12, padding: 6, backgroundColor: '#fff' },
  swipeCardActive: { borderColor: COLORS.accent, backgroundColor: COLORS.accentSoft },
  swipeImage: { width: 98, height: 110, borderRadius: 8, backgroundColor: '#f3f4f6' },
  swipeBrand: { marginTop: 6, fontSize: 10, color: COLORS.textMuted, fontWeight: '700' },
  swipeName: { marginTop: 2, fontSize: 11, color: COLORS.text, fontWeight: '700', lineHeight: 14 },
  empty: { color: COLORS.textMuted, paddingHorizontal: 16, paddingVertical: 16 },
});
