import { View, Text, FlatList, Image, TouchableOpacity, ActivityIndicator, Dimensions, StyleSheet, Alert } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useQuery } from '@tanstack/react-query';
import { WardrobeService } from '../../../src/services/wardrobeService';
import { Link, useRouter } from 'expo-router';
import { Camera, Sparkles, Trash2 } from 'lucide-react-native';
import { COLORS } from '../../../src/theme';
import { useState } from 'react';

const { width } = Dimensions.get('window');
const COLUMN_COUNT = 2;
const GAP = 12;
const ITEM_WIDTH = (width - 32 - GAP) / COLUMN_COUNT;

export default function WardrobeGrid() {
    const router = useRouter();
    const [deletingId, setDeletingId] = useState<string | null>(null);
    const { data: items, isLoading, error, refetch } = useQuery({
        queryKey: ['wardrobe'],
        queryFn: WardrobeService.getItems,
    });

  const analyzedCount = (items || []).filter((i: any) => i.status === 'analyzed' || i.status === 'completed').length;

    const confirmDelete = (item: any) => {
      Alert.alert(
        'Delete wardrobe item?',
        'This removes the uploaded image and derived analysis artifacts from your wardrobe.',
        [
          { text: 'Cancel', style: 'cancel' },
          {
            text: 'Delete',
            style: 'destructive',
            onPress: async () => {
              try {
                setDeletingId(item.id);
                await WardrobeService.deleteItem(item.id);
                await refetch();
              } catch (e: any) {
                Alert.alert('Delete failed', e?.message || 'Failed to delete item');
              } finally {
                setDeletingId(null);
              }
            }
          }
        ]
      );
    };

    const renderItem = ({ item }: { item: any }) => (
    <View style={[styles.tile, { width: ITEM_WIDTH, height: ITEM_WIDTH * 1.36 }]}>
      <Link href={`/(tabs)/wardrobe/${item.id}`} asChild>
      <TouchableOpacity style={{ flex: 1 }}>
        <Image source={{ uri: item.mask_url || item.image_url }} style={styles.tileImage} resizeMode="cover" />
        {item.status !== 'completed' && item.status !== 'analyzed' && (
          <View style={styles.statusOverlay}><Text style={styles.statusOverlayText}>{String(item.status || 'pending').toUpperCase()}</Text></View>
        )}
        <View style={styles.tileFooter}>
          <Text style={styles.tileCategory} numberOfLines={1}>{item.category || 'Item'}</Text>
          <Text style={styles.tileMeta} numberOfLines={1}>{item.color || item.status}</Text>
        </View>
      </TouchableOpacity>
      </Link>
      <TouchableOpacity
        onPress={() => confirmDelete(item)}
        disabled={deletingId === item.id}
        style={styles.deleteBtn}
      >
        {deletingId === item.id ? <ActivityIndicator size="small" color="#b91c1c" /> : <Trash2 color="#b91c1c" size={14} />}
      </TouchableOpacity>
    </View>
  );

  return (
    <SafeAreaView style={styles.container} edges={['top']}>
      <View style={styles.bgOrb} />
      <View style={styles.headerCard}>
        <View>
          <Text style={styles.kicker}>Private Closet</Text>
          <Text style={styles.title}>My Wardrobe</Text>
          <Text style={styles.subtitle}>{(items || []).length} items • {analyzedCount} analyzed for fit + matching</Text>
        </View>
        <TouchableOpacity onPress={() => router.push('/(tabs)/camera')} style={styles.addBtn}>
          <Camera color="#fff" size={18} />
        </TouchableOpacity>
      </View>

      {isLoading ? (
        <View style={styles.centered}><ActivityIndicator size="large" /><Text style={styles.helper}>Loading wardrobe…</Text></View>
      ) : error ? (
        <View style={styles.centered}>
          <Text style={[styles.helper, { color: COLORS.danger }]}>Failed to load wardrobe.</Text>
          <TouchableOpacity onPress={() => refetch()} style={styles.retryBtn}><Text style={styles.retryText}>Retry</Text></TouchableOpacity>
        </View>
      ) : (
        <FlatList
          data={items}
          renderItem={renderItem}
          keyExtractor={(item) => item.id}
          numColumns={COLUMN_COUNT}
          columnWrapperStyle={{ justifyContent: 'space-between' }}
          contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 20, paddingTop: 8 }}
          ListHeaderComponent={
            <View style={styles.tipCard}>
              <Sparkles color={COLORS.accentDark} size={14} />
              <Text style={styles.tipText}>Tap any analyzed item to open fit overlay, fabric/review signals, and matching-piece recommendations.</Text>
            </View>
          }
          ListEmptyComponent={<View style={styles.centered}><Text style={styles.helper}>No items yet. Add your first wardrobe item from Camera.</Text></View>}
        />
      )}
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f8fbff' },
  bgOrb: { position: 'absolute', top: -60, right: -60, width: 180, height: 180, borderRadius: 90, backgroundColor: '#bae6fd66' },
  headerCard: { margin: 16, marginBottom: 10, borderRadius: 18, backgroundColor: '#ffffffcc', borderWidth: 1, borderColor: '#e2e8f0', padding: 14, flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  kicker: { fontSize: 10, color: COLORS.textMuted, fontWeight: '700', textTransform: 'uppercase' },
  title: { marginTop: 4, fontSize: 22, fontWeight: '800', color: COLORS.text },
  subtitle: { marginTop: 4, fontSize: 12, color: COLORS.textMuted },
  addBtn: { width: 40, height: 40, borderRadius: 20, backgroundColor: COLORS.accent, alignItems: 'center', justifyContent: 'center' },
  centered: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: 20 },
  helper: { marginTop: 8, fontSize: 12, color: COLORS.textMuted, textAlign: 'center' },
  retryBtn: { marginTop: 10, borderRadius: 10, backgroundColor: '#fff', borderWidth: 1, borderColor: '#e2e8f0', paddingHorizontal: 14, paddingVertical: 8 },
  retryText: { color: COLORS.text, fontWeight: '700' },
  tipCard: { marginBottom: 12, borderRadius: 12, borderWidth: 1, borderColor: '#bae6fd', backgroundColor: '#ecfeff', padding: 10, flexDirection: 'row', gap: 8, alignItems: 'flex-start' },
  tipText: { flex: 1, fontSize: 12, color: '#0f172a', lineHeight: 16 },
  tile: { backgroundColor: '#fff', borderRadius: 14, overflow: 'hidden', marginBottom: 12, borderWidth: 1, borderColor: '#e2e8f0' },
  tileImage: { width: '100%', height: '78%' },
  statusOverlay: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, backgroundColor: '#00000033', alignItems: 'center', justifyContent: 'center' },
  statusOverlayText: { color: '#fff', fontWeight: '800', fontSize: 11 },
  tileFooter: { paddingHorizontal: 10, paddingVertical: 8 },
  tileCategory: { fontSize: 13, fontWeight: '700', color: COLORS.text, textTransform: 'capitalize' },
  tileMeta: { marginTop: 2, fontSize: 11, color: COLORS.textMuted, textTransform: 'capitalize' },
  deleteBtn: {
    position: 'absolute',
    top: 8,
    right: 8,
    width: 28,
    height: 28,
    borderRadius: 14,
    backgroundColor: '#fff',
    borderWidth: 1,
    borderColor: '#fecaca',
    alignItems: 'center',
    justifyContent: 'center',
  },
});
