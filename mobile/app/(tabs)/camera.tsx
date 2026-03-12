import { useState, useRef } from 'react';
import { View, Text, TouchableOpacity, Image, Alert, ActivityIndicator, StyleSheet, TextInput } from 'react-native';
import { CameraView, useCameraPermissions } from 'expo-camera';
import { useRouter } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Camera as CameraIcon, Check, X, RotateCcw, Sparkles } from 'lucide-react-native';
import { WardrobeService } from '../../src/services/wardrobeService';
import { COLORS } from '../../src/theme';

export default function CameraScreen() {
  const router = useRouter();
  const [permission, requestPermission] = useCameraPermissions();
  const cameraRef = useRef<CameraView>(null);
  const [photo, setPhoto] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [facing, setFacing] = useState<'front' | 'back'>('back');
  const [uploadTypeHint, setUploadTypeHint] = useState('');
  const [recommendationGoalPrompt, setRecommendationGoalPrompt] = useState('');

  if (!permission) return <View style={{ flex: 1, backgroundColor: '#fff' }} />;

  if (!permission.granted) {
    return (
      <SafeAreaView style={styles.permissionWrap}>
        <View style={styles.permissionCard}>
          <Text style={styles.permissionTitle}>Camera access required</Text>
          <Text style={styles.permissionText}>Use the camera to digitize wardrobe items. Photos are uploaded privately and category is inferred automatically by the analyzer.</Text>
          <TouchableOpacity onPress={requestPermission} style={styles.primaryBtn}>
            <Text style={styles.primaryBtnText}>Grant Permission</Text>
          </TouchableOpacity>
        </View>
      </SafeAreaView>
    );
  }

  async function takePicture() {
    if (!cameraRef.current) return;
    try {
      const captured = await cameraRef.current.takePictureAsync({ quality: 0.8, skipProcessing: true });
      if (captured?.uri) setPhoto(captured.uri);
    } catch {
      Alert.alert('Error', 'Failed to take photo');
    }
  }

  async function uploadPhoto() {
    if (!photo) return;
    setUploading(true);
    try {
      const result = await WardrobeService.uploadItem(photo, {
        uploadTypeHint,
        recommendationGoalPrompt,
      });
      router.replace(`/(tabs)/wardrobe/${result.id}`);
    } catch (e: any) {
      Alert.alert('Upload Failed', e.message || 'Upload failed');
      setUploading(false);
    }
  }

  if (photo) {
    return (
      <SafeAreaView style={styles.previewContainer} edges={['top']}>
        <View style={styles.previewHeader}>
          <TouchableOpacity onPress={() => setPhoto(null)} style={styles.iconBtn}><X color={COLORS.text} size={20} /></TouchableOpacity>
          <Text style={styles.previewTitle}>Review capture</Text>
          <View style={{ width: 36 }} />
        </View>
        <View style={styles.previewCard}>
          <Image source={{ uri: photo }} style={styles.previewImage} resizeMode="contain" />
        </View>
        <View style={styles.previewHint}>
          <Sparkles color={COLORS.accentDark} size={14} />
          <Text style={styles.previewHintText}>Add an upload type hint and what you want recommended. We parse the goal with an LLM and keep ranking deterministic.</Text>
        </View>
        <View style={styles.intentCard}>
          <Text style={styles.intentLabel}>What are you uploading? (optional)</Text>
          <TextInput
            value={uploadTypeHint}
            onChangeText={setUploadTypeHint}
            placeholder="pants, shirt, jacket..."
            placeholderTextColor="#94a3b8"
            style={styles.intentInput}
          />
          <Text style={[styles.intentLabel, { marginTop: 8 }]}>What do you want recommendations for?</Text>
          <TextInput
            value={recommendationGoalPrompt}
            onChangeText={setRecommendationGoalPrompt}
            placeholder="Matching office shirts under $80"
            placeholderTextColor="#94a3b8"
            style={styles.intentInput}
          />
        </View>
        <View style={styles.previewActions}>
          <TouchableOpacity onPress={() => setPhoto(null)} style={styles.secondaryAction} disabled={uploading}>
            <Text style={styles.secondaryActionText}>Retake</Text>
          </TouchableOpacity>
          <TouchableOpacity onPress={uploadPhoto} style={styles.primaryAction} disabled={uploading}>
            {uploading ? <ActivityIndicator color="#fff" /> : <><Check color="#fff" size={18} /><Text style={styles.primaryActionText}>Upload & Analyze</Text></>}
          </TouchableOpacity>
        </View>
      </SafeAreaView>
    );
  }

  return (
    <View style={styles.cameraScreen}>
      <CameraView style={{ flex: 1 }} facing={facing} ref={cameraRef}>
        <SafeAreaView style={styles.cameraOverlay} edges={['top']}>
          <View style={styles.cameraTopRow}>
            <TouchableOpacity onPress={() => router.back()} style={styles.glassBtn}>
              <X color="#fff" size={20} />
            </TouchableOpacity>
            <TouchableOpacity onPress={() => setFacing((p) => (p === 'back' ? 'front' : 'back'))} style={styles.glassBtn}>
              <RotateCcw color="#fff" size={18} />
            </TouchableOpacity>
          </View>

          <View style={styles.captureGuideWrap}>
            <Text style={styles.guideTitle}>Center one garment in frame</Text>
            <Text style={styles.guideText}>Use a plain background and good lighting for better landmarks, fit intelligence, and matching.</Text>
            <View style={styles.guideFrame}>
              <View style={[styles.corner, styles.cornerTL]} />
              <View style={[styles.corner, styles.cornerTR]} />
              <View style={[styles.corner, styles.cornerBL]} />
              <View style={[styles.corner, styles.cornerBR]} />
              <View style={styles.ghostSilhouette} />
            </View>
            <View style={styles.tipPill}>
              <Sparkles color="#fff" size={12} />
              <Text style={styles.tipPillText}>DeepFashion2 landmarks + segmentation run after upload</Text>
            </View>
          </View>

          <View style={styles.captureBottom}>
            <TouchableOpacity style={styles.shutterOuter} onPress={takePicture}>
              <View style={styles.shutterInner}><CameraIcon color={COLORS.text} size={20} /></View>
            </TouchableOpacity>
          </View>
        </SafeAreaView>
      </CameraView>
    </View>
  );
}

const styles = StyleSheet.create({
  permissionWrap: { flex: 1, backgroundColor: '#f8fbff', alignItems: 'center', justifyContent: 'center', padding: 20 },
  permissionCard: { width: '100%', borderRadius: 18, backgroundColor: '#fff', borderWidth: 1, borderColor: '#e2e8f0', padding: 18 },
  permissionTitle: { fontSize: 20, fontWeight: '800', color: COLORS.text },
  permissionText: { marginTop: 8, fontSize: 13, lineHeight: 18, color: COLORS.textMuted },
  primaryBtn: { marginTop: 14, borderRadius: 12, backgroundColor: COLORS.accent, paddingVertical: 12, alignItems: 'center' },
  primaryBtnText: { color: '#fff', fontWeight: '700' },

  cameraScreen: { flex: 1, backgroundColor: '#000' },
  cameraOverlay: { flex: 1, justifyContent: 'space-between', padding: 14 },
  cameraTopRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  glassBtn: { width: 36, height: 36, borderRadius: 18, backgroundColor: '#00000066', alignItems: 'center', justifyContent: 'center' },
  captureGuideWrap: { alignItems: 'center', paddingHorizontal: 12 },
  guideTitle: { color: '#fff', fontSize: 18, fontWeight: '800' },
  guideText: { color: '#e2e8f0', fontSize: 12, textAlign: 'center', marginTop: 6, lineHeight: 16, maxWidth: 300 },
  guideFrame: { marginTop: 16, width: '90%', maxWidth: 320, aspectRatio: 0.75, borderRadius: 18, backgroundColor: '#ffffff10', borderWidth: 1, borderColor: '#ffffff30', overflow: 'hidden', justifyContent: 'center', alignItems: 'center' },
  ghostSilhouette: { width: '55%', height: '70%', borderRadius: 26, borderWidth: 2, borderColor: '#ffffff44', borderStyle: 'dashed' },
  corner: { position: 'absolute', width: 26, height: 26, borderColor: '#fff', borderWidth: 3 },
  cornerTL: { top: 10, left: 10, borderRightWidth: 0, borderBottomWidth: 0 },
  cornerTR: { top: 10, right: 10, borderLeftWidth: 0, borderBottomWidth: 0 },
  cornerBL: { bottom: 10, left: 10, borderRightWidth: 0, borderTopWidth: 0 },
  cornerBR: { bottom: 10, right: 10, borderLeftWidth: 0, borderTopWidth: 0 },
  tipPill: { marginTop: 12, borderRadius: 999, backgroundColor: '#00000066', paddingHorizontal: 10, paddingVertical: 6, flexDirection: 'row', alignItems: 'center', gap: 6 },
  tipPillText: { color: '#fff', fontSize: 11, fontWeight: '600' },
  captureBottom: { alignItems: 'center', paddingBottom: 18 },
  shutterOuter: { width: 78, height: 78, borderRadius: 39, borderWidth: 3, borderColor: '#fff', alignItems: 'center', justifyContent: 'center', backgroundColor: '#ffffff20' },
  shutterInner: { width: 62, height: 62, borderRadius: 31, backgroundColor: '#fff', alignItems: 'center', justifyContent: 'center' },

  previewContainer: { flex: 1, backgroundColor: '#f8fbff', padding: 16 },
  previewHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 },
  iconBtn: { width: 36, height: 36, borderRadius: 18, backgroundColor: '#fff', borderWidth: 1, borderColor: '#e2e8f0', alignItems: 'center', justifyContent: 'center' },
  previewTitle: { fontSize: 16, fontWeight: '800', color: COLORS.text },
  previewCard: { flex: 1, borderRadius: 18, borderWidth: 1, borderColor: '#e2e8f0', backgroundColor: '#fff', overflow: 'hidden' },
  previewImage: { width: '100%', height: '100%' },
  previewHint: { marginTop: 12, borderRadius: 12, borderWidth: 1, borderColor: '#bae6fd', backgroundColor: '#ecfeff', padding: 10, flexDirection: 'row', alignItems: 'flex-start', gap: 8 },
  previewHintText: { flex: 1, color: '#0f172a', fontSize: 12, lineHeight: 16 },
  intentCard: { marginTop: 10, borderRadius: 12, borderWidth: 1, borderColor: '#e2e8f0', backgroundColor: '#fff', padding: 10 },
  intentLabel: { fontSize: 11, color: COLORS.textMuted, fontWeight: '700' },
  intentInput: { marginTop: 6, borderRadius: 10, borderWidth: 1, borderColor: '#e2e8f0', backgroundColor: '#f8fafc', paddingHorizontal: 10, paddingVertical: 10, color: COLORS.text, fontSize: 13 },
  previewActions: { marginTop: 12, flexDirection: 'row', gap: 10 },
  secondaryAction: { flex: 1, borderRadius: 12, borderWidth: 1, borderColor: '#e2e8f0', backgroundColor: '#fff', paddingVertical: 12, alignItems: 'center' },
  secondaryActionText: { color: COLORS.text, fontWeight: '700' },
  primaryAction: { flex: 1.4, borderRadius: 12, backgroundColor: COLORS.accent, paddingVertical: 12, alignItems: 'center', justifyContent: 'center', flexDirection: 'row', gap: 8 },
  primaryActionText: { color: '#fff', fontWeight: '700' },
});
