import { useEffect, useMemo, useState } from 'react';
import { View, Text, TouchableOpacity, FlatList, ActivityIndicator, Image, StyleSheet, ScrollView, TextInput } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Camera, ChevronRight, Sparkles, TrendingUp, Ruler, Wand2 } from 'lucide-react-native';
import { COLORS } from '../../src/theme';
import { ExperienceService, ExperienceHomeProduct, ExperienceHomeResponse } from '../../src/services/experienceService';

export default function StyleScreen() {
  const router = useRouter();
  const [home, setHome] = useState<ExperienceHomeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [categoryQuery, setCategoryQuery] = useState('');
  const [selectedCategory, setSelectedCategory] = useState<string>('');

  useEffect(() => {
    (async () => {
      try {
        const res = await ExperienceService.getHome(8);
        setHome(res);
      } catch (e) {
        console.warn('Style home load failed', e);
        setHome(null);
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const hasPersonalized = (home?.recommendations?.length || 0) > 0;
  const feed = useMemo(() => (hasPersonalized ? (home?.recommendations || []) : (home?.trending || [])), [hasPersonalized, home?.recommendations, home?.trending]);
  const categories = home?.categories || [];
  const filteredCategories = useMemo(() => {
    const q = categoryQuery.trim().toLowerCase();
    if (!q) return categories;
    return categories.filter((c) => c.toLowerCase().includes(q));
  }, [categoryQuery, categories]);
  const fitCompleteness = Math.round(((home?.fit_profile?.completeness || 0) * 100));

  const openProduct = async (product: ExperienceHomeProduct) => {
    try { await ExperienceService.recordProductView(product.product_id); } catch {}
    if (home?.recent_wardrobe?.[0]?.id) {
      router.push({ pathname: '/(tabs)/wardrobe/recommendations', params: { id: home.recent_wardrobe[0].id, name: product.name } });
    }
  };

  return (
    <SafeAreaView style={styles.container} edges={['top']}>
      <View style={styles.bgOrbA} />
      <View style={styles.bgOrbB} />
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.heroCard}>
          <View style={styles.heroTopRow}>
            <View style={{ flex: 1 }}>
              <Text style={styles.kicker}>Closet Intelligence</Text>
              <Text style={styles.title}>Complete the outfit, don’t replace it</Text>
              <Text style={styles.subtitle}>
                Upload a wardrobe item, let the app infer its category, and get matching pieces with fit-aware recommendations.
              </Text>
            </View>
            <TouchableOpacity style={styles.cameraFab} onPress={() => router.push('/(tabs)/camera')}>
              <Camera color="#fff" size={18} />
            </TouchableOpacity>
          </View>

          <View style={styles.statsRow}>
            <MiniStat label="Wardrobe" value={String(home?.wardrobe_stats?.total || 0)} />
            <MiniStat label="Analyzed" value={String(home?.wardrobe_stats?.analyzed || 0)} />
            <MiniStat label="Fit Profile" value={`${fitCompleteness}%`} />
          </View>

          <View style={styles.quickActions}>
            <TouchableOpacity style={styles.quickCard} onPress={() => router.push('/(tabs)/profile/measurements')}>
              <Ruler color={COLORS.accentDark} size={16} />
              <Text style={styles.quickTitle}>Fit Profile</Text>
              <Text style={styles.quickDesc}>Body dimensions + ideal fit</Text>
            </TouchableOpacity>
            <TouchableOpacity style={styles.quickCard} onPress={() => router.push('/(tabs)/try-on')}>
              <Wand2 color={COLORS.accentDark} size={16} />
              <Text style={styles.quickTitle}>Avatar / Try-On</Text>
              <Text style={styles.quickDesc}>2D preview + outfit swipe</Text>
            </TouchableOpacity>
          </View>
        </View>

        <View style={styles.sectionCard}>
          <View style={styles.sectionHeader}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
              {hasPersonalized ? <Sparkles color={COLORS.accentDark} size={15} /> : <TrendingUp color={COLORS.success} size={15} />}
              <Text style={styles.sectionTitle}>{hasPersonalized ? 'Recommendations for You' : 'Trending for First-Time Users'}</Text>
            </View>
            <TouchableOpacity onPress={() => router.push('/(tabs)/wardrobe')}>
              <Text style={styles.link}>Wardrobe</Text>
            </TouchableOpacity>
          </View>
          {loading ? (
            <View style={styles.centered}><ActivityIndicator /><Text style={styles.helperText}>Loading recommendations…</Text></View>
          ) : (
            <FlatList
              horizontal
              data={feed.slice(0, 10)}
              keyExtractor={(item) => `${item.product_id}`}
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={{ gap: 10 }}
              renderItem={({ item }) => (
                <TouchableOpacity style={styles.productCard} onPress={() => openProduct(item)}>
                  <View style={styles.productImageWrap}>
                    {item.primary_image_url ? (
                      <Image source={{ uri: item.primary_image_url }} style={styles.productImage} resizeMode="cover" />
                    ) : (
                      <View style={[styles.productImage, styles.placeholder]} />
                    )}
                    {item.match_score != null && (
                      <View style={styles.scorePill}><Text style={styles.scoreText}>{Math.round(item.match_score * 100)}%</Text></View>
                    )}
                  </View>
                  <Text style={styles.productBrand} numberOfLines={1}>{item.brand}</Text>
                  <Text style={styles.productName} numberOfLines={2}>{item.name}</Text>
                  {!!item.price && <Text style={styles.productPrice}>${item.price.toFixed(2)}</Text>}
                </TouchableOpacity>
              )}
              ListEmptyComponent={<Text style={styles.helperText}>Upload and analyze one wardrobe item to get personalized matches.</Text>}
            />
          )}
        </View>

        <View style={styles.sectionCard}>
          <Text style={styles.sectionTitle}>Wardrobe Gaps</Text>
          {(home?.gap_cards || []).slice(0, 3).map((card, idx) => (
            <View key={`${card.title}-${idx}`} style={styles.gapCard}>
              <Text style={styles.gapTitle}>{card.title}</Text>
              <Text style={styles.gapDesc}>{card.description}</Text>
              {!!card.target_category && (
                <TouchableOpacity onPress={() => setSelectedCategory(card.target_category || '')} style={styles.inlineAction}>
                  <Text style={styles.inlineActionText}>Use {card.target_category} as target</Text>
                  <ChevronRight color={COLORS.accentDark} size={13} />
                </TouchableOpacity>
              )}
            </View>
          ))}
        </View>

        <View style={styles.sectionCard}>
          <Text style={styles.sectionTitle}>Clothing Categories</Text>
          <Text style={styles.helperText}>Search categories. If catalog coverage is missing, desktop category page can trigger live RAG brand retrieval and cache normalized results.</Text>
          <TextInput
            style={styles.searchInput}
            placeholder="Search categories"
            placeholderTextColor="#94a3b8"
            value={categoryQuery}
            onChangeText={setCategoryQuery}
          />
          <View style={styles.chipWrap}>
            {filteredCategories.slice(0, 24).map((c) => (
              <TouchableOpacity key={c} onPress={() => setSelectedCategory(c)} style={[styles.chip, selectedCategory === c && styles.chipActive]}>
                <Text style={[styles.chipText, selectedCategory === c && styles.chipTextActive]}>{c}</Text>
              </TouchableOpacity>
            ))}
          </View>
        </View>

        <TouchableOpacity style={styles.uploadStrip} onPress={() => router.push('/(tabs)/camera')}>
          <View style={styles.uploadIcon}><Camera color={COLORS.accentDark} size={18} /></View>
          <View style={{ flex: 1 }}>
            <Text style={styles.uploadTitle}>Scan a wardrobe item</Text>
            <Text style={styles.uploadSub}>Upload is category-agnostic. DeepFashion2 + analysis pipeline infers garment type and routes recommendations from My Wardrobe.</Text>
          </View>
          <ChevronRight color={COLORS.accentDark} size={18} />
        </TouchableOpacity>
      </ScrollView>
    </SafeAreaView>
  );
}

function MiniStat({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.miniStat}>
      <Text style={styles.miniLabel}>{label}</Text>
      <Text style={styles.miniValue}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f8fbff' },
  content: { padding: 16, paddingBottom: 28, gap: 14 },
  bgOrbA: { position: 'absolute', top: -80, right: -60, width: 220, height: 220, borderRadius: 110, backgroundColor: '#bae6fd66' },
  bgOrbB: { position: 'absolute', top: 260, left: -70, width: 180, height: 180, borderRadius: 90, backgroundColor: '#dbeafe88' },
  heroCard: { borderRadius: 18, backgroundColor: '#ffffffcc', borderWidth: 1, borderColor: '#e2e8f0', padding: 16 },
  heroTopRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 12 },
  kicker: { fontSize: 11, fontWeight: '700', color: COLORS.textMuted, textTransform: 'uppercase', letterSpacing: 1.2 },
  title: { fontSize: 24, fontWeight: '800', color: COLORS.text, marginTop: 4, lineHeight: 29 },
  subtitle: { fontSize: 13, color: COLORS.textMuted, marginTop: 8, lineHeight: 18 },
  cameraFab: { width: 38, height: 38, borderRadius: 19, backgroundColor: COLORS.accent, alignItems: 'center', justifyContent: 'center' },
  statsRow: { flexDirection: 'row', gap: 8, marginTop: 14 },
  miniStat: { flex: 1, borderRadius: 12, backgroundColor: '#fff', borderWidth: 1, borderColor: '#e2e8f0', padding: 10 },
  miniLabel: { fontSize: 10, color: COLORS.textMuted, textTransform: 'uppercase', fontWeight: '700' },
  miniValue: { fontSize: 18, color: COLORS.text, fontWeight: '800', marginTop: 2 },
  quickActions: { flexDirection: 'row', gap: 8, marginTop: 10 },
  quickCard: { flex: 1, borderRadius: 12, backgroundColor: '#fff', borderWidth: 1, borderColor: '#e2e8f0', padding: 10 },
  quickTitle: { marginTop: 8, fontSize: 13, fontWeight: '700', color: COLORS.text },
  quickDesc: { marginTop: 2, fontSize: 11, color: COLORS.textMuted, lineHeight: 15 },
  sectionCard: { borderRadius: 18, backgroundColor: '#ffffffcc', borderWidth: 1, borderColor: '#e2e8f0', padding: 14 },
  sectionHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 },
  sectionTitle: { fontSize: 16, fontWeight: '800', color: COLORS.text },
  link: { color: COLORS.accentDark, fontWeight: '700', fontSize: 12 },
  centered: { alignItems: 'center', justifyContent: 'center', paddingVertical: 20 },
  helperText: { marginTop: 6, color: COLORS.textMuted, fontSize: 12, lineHeight: 16 },
  productCard: { width: 148, borderRadius: 14, backgroundColor: '#fff', borderWidth: 1, borderColor: '#e2e8f0', padding: 8 },
  productImageWrap: { position: 'relative', borderRadius: 10, overflow: 'hidden', backgroundColor: '#f1f5f9' },
  productImage: { width: 132, height: 170 },
  placeholder: { backgroundColor: '#e5e7eb' },
  scorePill: { position: 'absolute', top: 6, right: 6, borderRadius: 8, backgroundColor: '#ffffffee', paddingHorizontal: 6, paddingVertical: 2, borderWidth: 1, borderColor: '#e2e8f0' },
  scoreText: { fontSize: 10, fontWeight: '700', color: COLORS.text },
  productBrand: { marginTop: 8, fontSize: 10, color: COLORS.textMuted, textTransform: 'uppercase', fontWeight: '700' },
  productName: { marginTop: 2, fontSize: 12, color: COLORS.text, fontWeight: '700', lineHeight: 16 },
  productPrice: { marginTop: 4, fontSize: 13, color: COLORS.text, fontWeight: '800' },
  gapCard: { borderRadius: 12, backgroundColor: '#fff', borderWidth: 1, borderColor: '#e2e8f0', padding: 12, marginTop: 8 },
  gapTitle: { fontSize: 13, fontWeight: '700', color: COLORS.text },
  gapDesc: { marginTop: 4, fontSize: 12, color: COLORS.textMuted, lineHeight: 16 },
  inlineAction: { marginTop: 8, flexDirection: 'row', alignItems: 'center', gap: 4 },
  inlineActionText: { color: COLORS.accentDark, fontWeight: '700', fontSize: 12 },
  searchInput: { marginTop: 10, borderRadius: 12, borderWidth: 1, borderColor: '#e2e8f0', backgroundColor: '#fff', paddingHorizontal: 12, paddingVertical: 10, color: COLORS.text },
  chipWrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 10 },
  chip: { borderRadius: 999, borderWidth: 1, borderColor: '#e2e8f0', backgroundColor: '#fff', paddingHorizontal: 10, paddingVertical: 6 },
  chipActive: { borderColor: '#7dd3fc', backgroundColor: '#ecfeff' },
  chipText: { fontSize: 12, color: COLORS.textMuted, fontWeight: '600', textTransform: 'capitalize' },
  chipTextActive: { color: COLORS.accentDark },
  uploadStrip: { borderRadius: 18, backgroundColor: '#ffffffcc', borderWidth: 1, borderColor: '#e2e8f0', padding: 14, flexDirection: 'row', alignItems: 'center', gap: 12 },
  uploadIcon: { width: 38, height: 38, borderRadius: 12, backgroundColor: '#e0f2fe', alignItems: 'center', justifyContent: 'center' },
  uploadTitle: { fontSize: 14, fontWeight: '800', color: COLORS.text },
  uploadSub: { marginTop: 2, fontSize: 11, color: COLORS.textMuted, lineHeight: 15 },
});
