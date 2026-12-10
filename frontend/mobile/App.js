import Workspace from './src/Workspace';
import React, { useRef, useState } from 'react';
import {
  ActivityIndicator,
  Image,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';
import { StatusBar } from 'expo-status-bar';
import { colors, PlateNumber, VnsBrand, VnsButton, VnsInput } from './src/ui';
import * as Picker from 'expo-image-picker';

const blue = colors.accent;
const api =
  Platform.OS === 'web' && __DEV__ && process.env.EXPO_PUBLIC_LOCAL_API_PORT
    ? window.location.protocol + '//' + window.location.hostname + ':' + process.env.EXPO_PUBLIC_LOCAL_API_PORT
    : process.env.EXPO_PUBLIC_SCANNER_URL;
const empty = { plate: '', state: '', rto_code: '', rto: '' };

async function request(path, options = {}, token = null, expire = () => {}) {
  if (!api) throw new Error('Set EXPO_PUBLIC_SCANNER_URL to the computer running the scanner.');
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 60000);
  try {
    const response = await fetch(api + path, {
      ...options,
      headers: { ...options['headers'], ...(token ? { Authorization: 'Bearer ' + token } : {}) },
      signal: controller.signal,
    });
    if (response.status === 401 && token) expire();
    if (response.status === 204) return null;
    const result = response.headers.get('content-type')?.includes('application/json')
      ? await response.json()
      : await response.text();
    if (!response.ok)
      throw new Error(
        Array.isArray(result.detail)
          ? result.detail.map((e) => e.loc.slice(1).join(' ') + ' ? ' + e.msg).join('\n')
          : result.detail || 'Service unavailable. Please try again.',
      );
    return result;
  } finally {
    clearTimeout(timer);
  }
}

function Button({ title, icon, onPress, secondary = false, disabled }) {
  return (
    <VnsButton
      label={title}
      icon={icon}
      onPress={onPress}
      disabled={disabled}
      variant={secondary ? 'secondary' : 'primary'}
    />
  );
}

function Scanner({ call, onPlateSelected, back }) {
  const [photo, setPhoto] = useState(null);
  const [details, setDetails] = useState(empty);
  const [message, setMessage] = useState('');
  const [choices, setChoices] = useState([]);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const work = async (fn) => {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    try {
      await fn();
    } catch (error) {
      setMessage(
        /network|fetch|abort/i.test(error.message)
          ? 'Scanner unavailable. Check the computer service and Wi-Fi, then try again.'
          : error.message,
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
  };
  const lookup = (number) =>
    work(async () => {
      const result = await call('/registration?number=' + encodeURIComponent(number.trim()));
      setDetails(result);
      setChoices([]);
      setMessage('Review the registration details below.');
    });
  const take = (camera) =>
    work(async () => {
      if (camera && !(await Picker.requestCameraPermissionsAsync()).granted) {
        setMessage('Allow camera access in Settings or choose a photo.');
        return;
      }
      /** @type {Picker.ImagePickerOptions} */
      const options = { mediaTypes: ['images'], base64: true, quality: 0.8 };
      const result = camera
        ? await Picker.launchCameraAsync(options)
        : await Picker.launchImageLibraryAsync(options);
      if (result.canceled) return;
      const asset = result.assets[0];
      setPhoto(asset.uri);
      setDetails(empty);
      setChoices([]);
      setMessage('Reading number plate…');
      if (!asset.base64) throw new Error('Could not open this photo. Please choose another.');
      const read = await call('/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'text/plain' },
        body: asset.base64,
      });
      setDetails({
        plate: read.plate || '',
        state: read.state,
        rto_code: read.rto_code,
        rto: read.rto,
      });
      setChoices(read.plate ? [] : read.candidates.map((item) => item.plate));
      setMessage(
        read.plate
          ? 'Plate read. Check the number against the photo.'
          : read.candidates.length
            ? 'Check the photo and select the matching number.'
            : 'No clear registration. Enter the number or try a closer photo.',
      );
    });
  return (
    <SafeAreaView style={s.safe}>
      <StatusBar style="dark" />
      <KeyboardAvoidingView
        style={{ flex: 1 }}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        <ScrollView contentContainerStyle={s.page} keyboardShouldPersistTaps="handled">
          <VnsBrand />
          <Button
            secondary
            title="Back to workspace"
            icon="arrow-back"
            onPress={back}
            disabled={busy}
          />
          <Text accessibilityRole="header" style={s.title}>
            Plate scanner
          </Text>
          <Text style={s.caption}>Capture a number plate to fill in the vehicle details.</Text>
          <View style={s.card}>
            <View style={s.preview}>
              {photo ? (
                <Image
                  source={{ uri: photo }}
                  resizeMode="contain"
                  style={StyleSheet.absoluteFill}
                  accessibilityLabel="Selected vehicle photo"
                />
              ) : (
                <View accessible accessibilityLabel="Example Indian number plate">
                  <PlateNumber value="MH 05 AZ 0425" />
                </View>
              )}
              {['tl', 'tr', 'bl', 'br'].map((key) => (
                <View key={key} style={[s.corner, s[key]]} />
              ))}
            </View>
            <View style={s.actions}>
              {Platform.OS !== 'web' && (
                <Button
                  title="Take photo"
                  icon="camera-outline"
                  onPress={() => take(true)}
                  disabled={busy}
                />
              )}
              <Button
                secondary={Platform.OS !== 'web'}
                title="Upload photo"
                icon="images-outline"
                onPress={() => take(false)}
                disabled={busy}
              />
            </View>
          </View>
          {!!message && (
            <View style={s.notice} accessibilityLiveRegion="polite">
              {busy && <ActivityIndicator color={blue} />}
              <Text style={s.noticeText}>{message}</Text>
            </View>
          )}
          {choices.map((p) => (
            <Button
              key={p}
              secondary
              title={p}
              icon="checkmark-circle-outline"
              disabled={busy}
              onPress={() => lookup(p)}
            />
          ))}
          <Text style={s.heading}>Registration details</Text>
          <View style={s.form}>
            <Text style={s.label}>Registration number</Text>
            <VnsInput
              accessibilityLabel="Registration number"
              value={details.plate}
              placeholder="MH05 AZ 0425"
              autoCapitalize="characters"
              autoCorrect={false}
              editable={!busy}
              maxLength={22}
              onChangeText={(plate) => {
                setDetails({ ...empty, plate });
                setMessage('');
                setChoices([]);
              }}
              onSubmitEditing={() => lookup(details.plate)}
              style={s.input}
            />
            <Pressable
              accessibilityRole="button"
              disabled={busy || !details.plate.trim()}
              onPress={() => lookup(details.plate)}
              style={s.lookup}
            >
              <Text style={{ color: blue, fontWeight: '600' }}>Look up details</Text>
            </Pressable>
            {[
              ['State / union territory', 'state'],
              ['RTO code', 'rto_code'],
              ['Registering office', 'rto'],
            ].map(([label, k]) => (
              <View key={k} style={s.row}>
                <Text style={s.label}>{label}</Text>
                <Text style={s.value}>
                  {details[k] || (details.rto_code && k === 'rto' ? 'Office unavailable' : '—')}
                </Text>
              </View>
            ))}
          </View>
          <Button
            title="Use this number"
            icon="checkmark"
            onPress={() => onPlateSelected(details.plate)}
            disabled={busy || !details.plate.trim()}
          />
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}
export default function App() {
  return (
    <SafeAreaProvider>
      <Workspace request={request} Scanner={Scanner} />
    </SafeAreaProvider>
  );
}
const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.background },
  page: {
    width: '100%',
    maxWidth: 640,
    alignSelf: 'center',
    padding: 16,
    paddingBottom: 40,
    gap: 16,
  },
  title: { fontSize: 32, letterSpacing: -0.7, fontWeight: '600', color: colors.ink },
  caption: { fontSize: 15, lineHeight: 22, color: colors.muted },
  card: {
    borderRadius: 12,
    backgroundColor: colors.surface,
    overflow: 'hidden',
    borderWidth: 1,
    borderColor: colors.border,
  },
  preview: {
    height: 188,
    backgroundColor: colors.accentHover,
    alignItems: 'center',
    justifyContent: 'center',
  },
  corner: { position: 'absolute', width: 16, height: 16, borderColor: colors.accentSurface },
  tl: { top: 16, left: 16, borderTopWidth: 2, borderLeftWidth: 2 },
  tr: { top: 16, right: 16, borderTopWidth: 2, borderRightWidth: 2 },
  bl: { bottom: 16, left: 16, borderBottomWidth: 2, borderLeftWidth: 2 },
  br: { bottom: 16, right: 16, borderBottomWidth: 2, borderRightWidth: 2 },
  actions: { flexDirection: 'row', flexWrap: 'wrap', padding: 12, gap: 8 },
  heading: { fontSize: 20, fontWeight: '600', color: colors.ink, marginTop: 8 },
  form: {
    padding: 16,
    borderRadius: 12,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  label: { color: colors.muted, fontSize: 14, lineHeight: 20 },
  input: { marginTop: 8 },
  lookup: { alignSelf: 'flex-start', justifyContent: 'center', minHeight: 44 },
  row: {
    paddingVertical: 12,
    borderTopWidth: 1,
    borderColor: colors.border,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  value: { flex: 1, textAlign: 'right', fontWeight: '600', color: colors.ink },
  notice: {
    padding: 12,
    borderRadius: 8,
    backgroundColor: colors.accentSurface,
    flexDirection: 'row',
    gap: 8,
  },
  noticeText: { flex: 1, color: colors.accent, lineHeight: 20 },
});
