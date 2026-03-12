import { useState, useEffect } from 'react';
import { View, Text, TextInput, TouchableOpacity, ScrollView, Alert, ActivityIndicator, StyleSheet } from 'react-native';
import { Stack, useRouter } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { ExperienceService } from '../../../src/services/experienceService';
import { COLORS } from '../../../src/theme';

const FITS = ['slim', 'regular', 'relaxed'];
const GOALS = ['office', 'casual', 'comfort', 'travel', 'capsule-wardrobe', 'date-night'];
const OCCASIONS = ['work', 'casual', 'weekend', 'formal', 'travel', 'gym'];

export default function MeasurementsScreen() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [completeness, setCompleteness] = useState(0);

  const [form, setForm] = useState<any>({
    height: '', weight: '', waist: '', chest: '', hips: '', inseam: '', shoulder_width: '',
    preferred_fit_tops: 'regular', preferred_fit_bottoms: 'regular', preferred_fit_outerwear: 'regular',
    fit_goals: [] as string[], occasion_focus: [] as string[],
  });

  useEffect(() => {
    loadData();
  }, []);

  async function loadData() {
    try {
      const data = await ExperienceService.getFitProfile();
      const m = data?.measurements || {};
      setCompleteness(Math.round((data?.completeness || 0) * 100));
      setForm((prev: any) => ({
        ...prev,
        height: m.height ?? '',
        weight: m.weight ?? '',
        waist: m.waist ?? '',
        chest: m.chest ?? '',
        hips: m.hips ?? '',
        inseam: m.inseam ?? '',
        shoulder_width: m.shoulder_width ?? '',
        preferred_fit_tops: data?.ideal_fit?.tops || 'regular',
        preferred_fit_bottoms: data?.ideal_fit?.bottoms || 'regular',
        preferred_fit_outerwear: data?.ideal_fit?.outerwear || 'regular',
        fit_goals: data?.fit_goals || [],
        occasion_focus: data?.occasion_focus || [],
      }));
    } catch (e) {
      console.warn(e);
    } finally {
      setLoading(false);
    }
  }

  function toggle(key: 'fit_goals' | 'occasion_focus', value: string) {
    setForm((prev: any) => {
      const next = new Set(prev[key] || []);
      next.has(value) ? next.delete(value) : next.add(value);
      return { ...prev, [key]: Array.from(next) };
    });
  }

  async function save() {
    setSaving(true);
    try {
      const payload = {
        ...form,
        height: form.height === '' ? null : Number(form.height),
        weight: form.weight === '' ? null : Number(form.weight),
        waist: form.waist === '' ? null : Number(form.waist),
        chest: form.chest === '' ? null : Number(form.chest),
        hips: form.hips === '' ? null : Number(form.hips),
        inseam: form.inseam === '' ? null : Number(form.inseam),
        shoulder_width: form.shoulder_width === '' ? null : Number(form.shoulder_width),
      };
      const res = await ExperienceService.saveFitProfile(payload);
      setCompleteness(Math.round((res?.completeness || 0) * 100));
      Alert.alert('Saved', 'Fit profile updated. Recommendations and try-on previews will use this profile.');
      router.back();
    } catch (e: any) {
      Alert.alert('Error', e.message || 'Failed to save fit profile');
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <SafeAreaView style={styles.centered}><ActivityIndicator /><Text style={styles.helper}>Loading fit profile…</Text></SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.container}>
      <Stack.Screen options={{ title: 'Fit Profile', headerBackTitle: 'Profile' }} />
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.card}>
          <Text style={styles.title}>Fit Profile</Text>
          <Text style={styles.subtitle}>Body dimensions + ideal fit preferences used for size guidance, fit intelligence, and avatar baseline.</Text>
          <View style={styles.readinessRow}>
            <Text style={styles.readinessLabel}>Completeness</Text>
            <Text style={styles.readinessValue}>{completeness}%</Text>
          </View>
          <View style={styles.progress}><View style={[styles.progressFill, { width: `${completeness}%` }]} /></View>
        </View>

        <View style={styles.card}>
          <Text style={styles.sectionTitle}>Measurements (cm)</Text>
          <View style={styles.grid}>
            {[
              ['height', 'Height'], ['weight', 'Weight (kg)'], ['waist', 'Waist'], ['chest', 'Chest'], ['hips', 'Hips'], ['inseam', 'Inseam'], ['shoulder_width', 'Shoulder'],
            ].map(([key, label]) => (
              <View key={key} style={styles.fieldWrap}>
                <Text style={styles.label}>{label}</Text>
                <TextInput
                  style={styles.input}
                  keyboardType="numeric"
                  value={String(form[key])}
                  onChangeText={(v) => setForm((prev: any) => ({ ...prev, [key]: v }))}
                />
              </View>
            ))}
          </View>
        </View>

        <View style={styles.card}>
          <Text style={styles.sectionTitle}>Ideal Fit Preferences</Text>
          {[
            ['preferred_fit_tops', 'Tops'], ['preferred_fit_bottoms', 'Bottoms'], ['preferred_fit_outerwear', 'Outerwear'],
          ].map(([key, label]) => (
            <View key={key} style={{ marginTop: 10 }}>
              <Text style={styles.label}>{label}</Text>
              <View style={styles.chips}>
                {FITS.map((fit) => (
                  <TouchableOpacity key={fit} onPress={() => setForm((prev: any) => ({ ...prev, [key]: fit }))} style={[styles.chip, form[key] === fit && styles.chipActive]}>
                    <Text style={[styles.chipText, form[key] === fit && styles.chipTextActive]}>{fit}</Text>
                  </TouchableOpacity>
                ))}
              </View>
            </View>
          ))}
        </View>

        <View style={styles.card}>
          <Text style={styles.sectionTitle}>Goals & Occasions</Text>
          <Text style={styles.label}>Fit Goals</Text>
          <View style={styles.chips}>
            {GOALS.map((goal) => (
              <TouchableOpacity key={goal} onPress={() => toggle('fit_goals', goal)} style={[styles.chip, form.fit_goals.includes(goal) && styles.chipActive]}>
                <Text style={[styles.chipText, form.fit_goals.includes(goal) && styles.chipTextActive]}>{goal}</Text>
              </TouchableOpacity>
            ))}
          </View>
          <Text style={[styles.label, { marginTop: 12 }]}>Occasion Focus</Text>
          <View style={styles.chips}>
            {OCCASIONS.map((occ) => (
              <TouchableOpacity key={occ} onPress={() => toggle('occasion_focus', occ)} style={[styles.chip, form.occasion_focus.includes(occ) && styles.chipActive]}>
                <Text style={[styles.chipText, form.occasion_focus.includes(occ) && styles.chipTextActive]}>{occ}</Text>
              </TouchableOpacity>
            ))}
          </View>
        </View>

        <TouchableOpacity style={styles.saveBtn} onPress={save} disabled={saving}>
          {saving ? <ActivityIndicator color="#fff" /> : <Text style={styles.saveText}>Save Fit Profile</Text>}
        </TouchableOpacity>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f8fbff' },
  centered: { flex: 1, backgroundColor: '#f8fbff', alignItems: 'center', justifyContent: 'center' },
  helper: { marginTop: 8, color: COLORS.textMuted },
  content: { padding: 16, gap: 12, paddingBottom: 28 },
  card: { borderRadius: 16, backgroundColor: '#ffffffcc', borderWidth: 1, borderColor: '#e2e8f0', padding: 14 },
  title: { fontSize: 22, fontWeight: '800', color: COLORS.text },
  subtitle: { marginTop: 6, fontSize: 12, lineHeight: 17, color: COLORS.textMuted },
  readinessRow: { marginTop: 10, flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  readinessLabel: { fontSize: 12, color: COLORS.textMuted, fontWeight: '700' },
  readinessValue: { fontSize: 16, color: COLORS.text, fontWeight: '800' },
  progress: { marginTop: 6, height: 8, borderRadius: 999, backgroundColor: '#e2e8f0', overflow: 'hidden' },
  progressFill: { height: '100%', backgroundColor: COLORS.accent },
  sectionTitle: { fontSize: 15, fontWeight: '800', color: COLORS.text, marginBottom: 6 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  fieldWrap: { width: '48%' },
  label: { fontSize: 11, color: COLORS.textMuted, fontWeight: '700', textTransform: 'uppercase', marginBottom: 4 },
  input: { borderWidth: 1, borderColor: '#e2e8f0', backgroundColor: '#fff', borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10, color: COLORS.text },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { borderRadius: 999, borderWidth: 1, borderColor: '#e2e8f0', backgroundColor: '#fff', paddingHorizontal: 10, paddingVertical: 6 },
  chipActive: { borderColor: '#7dd3fc', backgroundColor: '#ecfeff' },
  chipText: { fontSize: 12, color: COLORS.textMuted, fontWeight: '600' },
  chipTextActive: { color: COLORS.accentDark },
  saveBtn: { marginTop: 2, borderRadius: 14, backgroundColor: COLORS.accent, paddingVertical: 14, alignItems: 'center' },
  saveText: { color: '#fff', fontWeight: '800', fontSize: 15 },
});
