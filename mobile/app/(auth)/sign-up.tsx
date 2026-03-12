import { useState } from 'react';
import { View, Text, TextInput, TouchableOpacity, Alert, ActivityIndicator, ScrollView, StyleSheet } from 'react-native';
import { Link, router } from 'expo-router';
import { supabase } from '../../src/lib/supabase';
import { COLORS } from '../../src/theme';

const GENDERS = [
  { value: 'male', label: 'Male' },
  { value: 'female', label: 'Female' },
  { value: 'unisex', label: 'Prefer Unisex' },
] as const;

export default function SignUp() {
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [gender, setGender] = useState<'' | 'male' | 'female' | 'unisex'>('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);

  async function signUpWithEmail() {
    if (!firstName.trim() || !lastName.trim() || !email.trim() || !password || !gender) {
      Alert.alert('Missing information', 'First name, last name, email, password, and gender are required.');
      return;
    }

    setLoading(true);
    const { error } = await supabase.auth.signUp({
      email: email.trim(),
      password,
      options: {
        data: {
          first_name: firstName.trim(),
          last_name: lastName.trim(),
          gender,
          phone: phone.trim() || null,
        },
      },
    });

    if (error) {
      Alert.alert('Sign Up Error', error.message);
    } else {
      Alert.alert('Success', 'Please check your inbox for email verification!');
      router.back();
    }
    setLoading(false);
  }

  return (
    <View style={styles.container}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <View style={styles.headerCard}>
          <Text style={styles.title}>Create Account</Text>
          <Text style={styles.subtitle}>We use your gender preference to default recommendations to male/female + unisex. Mobile number is optional.</Text>
        </View>

        <View style={styles.formCard}>
          <View style={styles.row}>
            <Field label="First Name" value={firstName} onChangeText={setFirstName} placeholder="Lalith" />
            <Field label="Last Name" value={lastName} onChangeText={setLastName} placeholder="Bachu" />
          </View>
          <Field label="Email" value={email} onChangeText={setEmail} placeholder="you@example.com" autoCapitalize="none" keyboardType="email-address" />

          <View style={{ marginTop: 12 }}>
            <Text style={styles.label}>Gender</Text>
            <View style={styles.chips}>
              {GENDERS.map((g) => (
                <TouchableOpacity key={g.value} onPress={() => setGender(g.value)} style={[styles.chip, gender === g.value && styles.chipActive]}>
                  <Text style={[styles.chipText, gender === g.value && styles.chipTextActive]}>{g.label}</Text>
                </TouchableOpacity>
              ))}
            </View>
          </View>

          <Field label="Mobile Number (Optional)" value={phone} onChangeText={setPhone} placeholder="+1 555 123 4567" keyboardType="phone-pad" />
          <Field label="Password" value={password} onChangeText={setPassword} placeholder="••••••••" secureTextEntry />

          <TouchableOpacity style={styles.primaryBtn} onPress={signUpWithEmail} disabled={loading}>
            {loading ? <ActivityIndicator color="white" /> : <Text style={styles.primaryBtnText}>Sign Up</Text>}
          </TouchableOpacity>

          <View style={styles.footerRow}>
            <Text style={styles.footerText}>Already have an account? </Text>
            <Link href="/(auth)/sign-in" asChild>
              <TouchableOpacity>
                <Text style={styles.footerLink}>Sign In</Text>
              </TouchableOpacity>
            </Link>
          </View>
        </View>
      </ScrollView>
    </View>
  );
}

function Field(props: any) {
  return (
    <View style={{ marginTop: 12, flex: 1 }}>
      <Text style={styles.label}>{props.label}</Text>
      <TextInput
        style={styles.input}
        placeholder={props.placeholder}
        placeholderTextColor="#94a3b8"
        value={props.value}
        onChangeText={props.onChangeText}
        autoCapitalize={props.autoCapitalize ?? 'words'}
        keyboardType={props.keyboardType}
        secureTextEntry={props.secureTextEntry}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f8fbff' },
  content: { padding: 20, paddingTop: 56, paddingBottom: 28 },
  headerCard: { borderRadius: 18, backgroundColor: '#ffffffcc', borderWidth: 1, borderColor: '#e2e8f0', padding: 16 },
  title: { fontSize: 28, fontWeight: '800', color: COLORS.text },
  subtitle: { marginTop: 8, fontSize: 12, color: COLORS.textMuted, lineHeight: 17 },
  formCard: { marginTop: 14, borderRadius: 18, backgroundColor: '#ffffffcc', borderWidth: 1, borderColor: '#e2e8f0', padding: 16 },
  row: { flexDirection: 'row', gap: 10 },
  label: { fontSize: 12, color: COLORS.textMuted, fontWeight: '700', marginBottom: 6, textTransform: 'uppercase' },
  input: { borderWidth: 1, borderColor: '#e2e8f0', backgroundColor: '#fff', borderRadius: 12, paddingHorizontal: 12, paddingVertical: 12, color: COLORS.text },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { borderWidth: 1, borderColor: '#e2e8f0', backgroundColor: '#fff', borderRadius: 999, paddingHorizontal: 12, paddingVertical: 8 },
  chipActive: { borderColor: '#7dd3fc', backgroundColor: '#ecfeff' },
  chipText: { color: COLORS.textMuted, fontWeight: '700', fontSize: 12 },
  chipTextActive: { color: COLORS.accentDark },
  primaryBtn: { marginTop: 16, backgroundColor: '#0f172a', borderRadius: 12, paddingVertical: 14, alignItems: 'center' },
  primaryBtnText: { color: '#fff', fontWeight: '800', fontSize: 16 },
  footerRow: { flexDirection: 'row', justifyContent: 'center', marginTop: 16 },
  footerText: { color: COLORS.textMuted },
  footerLink: { color: COLORS.text, fontWeight: '800' },
});
