import { View, Text, TouchableOpacity, ScrollView, StyleSheet } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { useAuthStore } from '../../src/store/useAuthStore';
import { COLORS } from '../../src/theme';
import { ExperienceService } from '../../src/services/experienceService';
import { useEffect, useState } from 'react';
import { Database, Ruler, UserCircle2, Wand2 } from 'lucide-react-native';

export default function ProfileScreen() {
  const router = useRouter();
  const { signOut, session } = useAuthStore();
  const [affiliateSummary, setAffiliateSummary] = useState<{ offers: number; retailers: number } | null>(null);

  useEffect(() => {
    ExperienceService.affiliateStatus()
      .then((s) => setAffiliateSummary({ offers: s.offers_imported || 0, retailers: s.retailers_imported || 0 }))
      .catch(() => setAffiliateSummary(null));
  }, []);

  return (
    <SafeAreaView style={styles.container}>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.heroCard}>
          <Text style={styles.kicker}>Account</Text>
          <Text style={styles.title}>Profile</Text>
          <Text style={styles.subtitle}>Logged in as {session?.user.email}</Text>
        </View>

        <TouchableOpacity style={styles.rowCard} onPress={() => router.push('/(tabs)/profile/measurements')}>
          <Ruler color={COLORS.accentDark} size={18} />
          <View style={{ flex: 1 }}>
            <Text style={styles.rowTitle}>Fit Profile</Text>
            <Text style={styles.rowDesc}>Measurements + ideal fit preferences</Text>
          </View>
          <Text style={styles.chev}>›</Text>
        </TouchableOpacity>

        <TouchableOpacity style={styles.rowCard} onPress={() => router.push('/(tabs)/try-on')}>
          <Wand2 color={COLORS.accentDark} size={18} />
          <View style={{ flex: 1 }}>
            <Text style={styles.rowTitle}>Outfit Builder / Try-On</Text>
            <Text style={styles.rowDesc}>Avatar preview + matching-piece swipe flow</Text>
          </View>
          <Text style={styles.chev}>›</Text>
        </TouchableOpacity>

        <View style={styles.rowCard}>
          <Database color={COLORS.accentDark} size={18} />
          <View style={{ flex: 1 }}>
            <Text style={styles.rowTitle}>Affiliate Catalog Pipeline</Text>
            <Text style={styles.rowDesc}>
              {affiliateSummary ? `${affiliateSummary.retailers} retailers • ${affiliateSummary.offers} offers imported` : 'Status unavailable'}
            </Text>
          </View>
        </View>

        <View style={styles.infoCard}>
          <UserCircle2 color={COLORS.accentDark} size={16} />
          <Text style={styles.infoText}>Avatar profile is managed from the Try-On tab and uses your fit profile as the baseline.</Text>
        </View>

        <TouchableOpacity style={styles.signOutBtn} onPress={signOut}>
          <Text style={styles.signOutText}>Sign Out</Text>
        </TouchableOpacity>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f8fbff' },
  content: { padding: 16, gap: 12, paddingBottom: 28 },
  heroCard: { borderRadius: 18, backgroundColor: '#ffffffcc', borderWidth: 1, borderColor: '#e2e8f0', padding: 14 },
  kicker: { fontSize: 10, color: COLORS.textMuted, fontWeight: '700', textTransform: 'uppercase' },
  title: { marginTop: 4, fontSize: 24, fontWeight: '800', color: COLORS.text },
  subtitle: { marginTop: 4, fontSize: 12, color: COLORS.textMuted },
  rowCard: { borderRadius: 14, backgroundColor: '#fff', borderWidth: 1, borderColor: '#e2e8f0', padding: 14, flexDirection: 'row', gap: 12, alignItems: 'center' },
  rowTitle: { fontSize: 14, fontWeight: '800', color: COLORS.text },
  rowDesc: { marginTop: 2, fontSize: 12, color: COLORS.textMuted },
  chev: { fontSize: 24, color: '#94a3b8', marginTop: -2 },
  infoCard: { borderRadius: 14, backgroundColor: '#ecfeff', borderWidth: 1, borderColor: '#bae6fd', padding: 12, flexDirection: 'row', gap: 8, alignItems: 'flex-start' },
  infoText: { flex: 1, fontSize: 12, lineHeight: 16, color: '#0f172a' },
  signOutBtn: { marginTop: 4, borderRadius: 14, backgroundColor: '#fef2f2', borderWidth: 1, borderColor: '#fecaca', paddingVertical: 14, alignItems: 'center' },
  signOutText: { color: '#b91c1c', fontWeight: '800' },
});
