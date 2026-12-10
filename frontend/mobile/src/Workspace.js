import Registration, { inr } from './Registration';
import ProfilePassword from './ProfilePassword';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AppState,
  Linking,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
  useWindowDimensions,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Ionicons from '@expo/vector-icons/Ionicons';
import { colors, controls, PlateNumber, VnsBrand, VnsButton, VnsInput } from './ui';
import VoiceCalls, { unavailableReason, voiceSupported } from './VoiceCalls';

const prefix = '/api/v1';
const profileKeys = ['name', 'email', 'address', 'city', 'pincode'];
const title = (k) => k.replace(/_/g, ' ').replace(/^./, (ch) => ch.toUpperCase());
const enc = encodeURIComponent;
const json = (method, data) => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
});

const navigation = [
  ['Garage', 'car-outline'],
  ['Lookup', 'search-outline'],
  ['Alerts', 'notifications-outline'],
  ['Plans', 'card-outline'],
  ['Profile', 'person-circle-outline'],
];
const statusLabel = { VERIFIED: 'Verified', PENDING: 'Pending review', REJECTED: 'Rejected' };

function Tab({ label, icon, selected, onPress, count = null, width = false }) {
  const [focused, setFocused] = useState(false);
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={count ? label + ' (' + count + ')' : label}
      accessibilityState={{ selected }}
      onPress={onPress}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
      style={({ pressed }) => [
        s.tab,
        width && s.tabWide,
        selected && s.tabSelected,
        pressed && s.tabHover,
        focused && controls.focused,
      ]}
    >
      <Ionicons name={icon} size={19} color={selected ? colors.accent : colors.muted} />
      <Text style={[s.tabText, selected && s.tabTextSelected]}>
        {label}
        {count ? ' ' + count : ''}
      </Text>
    </Pressable>
  );
}
function Info({ data }) {
  return (
    <View style={s.summary}>
      {Object.entries(data || {})
        .filter(([, v]) => v != null && typeof v !== 'object')
        .map(([k, v]) => (
          <View key={k} style={s.line}>
            <Text style={s.label}>{title(k)}</Text>
            <Text selectable style={s.value}>
              {String(v)}
            </Text>
          </View>
        ))}
    </View>
  );
}
export default function Workspace({ request, Scanner }) {
  const { width } = useWindowDimensions();
  const wide = width >= 768;
  const [session, setSession] = useState(null);
  const [guestLookup, setGuestLookup] = useState(false);
  const [emailCode, setEmailCode] = useState(''),
    [emailSent, setEmailSent] = useState(false);
  const [mode, setMode] = useState('sign_in'),
    [loginAddress, setLoginAddress] = useState('');
  const [otp, setOtp] = useState(''),
    [sent, setSent] = useState(false);
  const [method, setMethod] = useState('password'),
    [password, setPassword] = useState('');
  const choosingPassword = mode === 'sign_up' || mode === 'set_password';
  const passwordLogin = mode === 'sign_in' && method === 'password';
  const passwordLength = Array.from(password.normalize('NFC')).length;
  const validLength = passwordLength >= 15 && passwordLength <= 128;
  const [inbox, setInbox] = useState([]),
    [inboxUnavailable, setInboxUnavailable] = useState(false);
  const sessionToken = session?.token;
  const legacy = mode === 'legacy';
  const loginPath = legacy ? '/auth/otp' : '/auth/email/otp';
  const loginBody = legacy
    ? { phone: loginAddress }
    : { email: loginAddress.trim(), purpose: mode };
  const [tab, setTab] = useState('Garage'),
    [scanning, scan] = useState(false);
  const [form, setForm] = useState(/** @type {Record<string,string>} */ ({})),
    [plans, setPlans] = useState([]),
    [cars, setCars] = useState([]);
  const [focusedVehicle, setFocusedVehicle] = useState(null);
  const [showVehicleSearch, setShowVehicleSearch] = useState(false);
  const [profile, setProfile] = useState(null),
    [car, setCar] = useState(null),
    [alerts, setAlerts] = useState([]);
  const [claims, setClaims] = useState([]);
  const [plan, setPlan] = useState(null),
    [found, setFound] = useState(null),
    [payment, setPayment] = useState(null);
  const [message, msg] = useState(''),
    [busy, setBusy] = useState(false),
    [confirm, setConfirm] = useState('');
  const [catalog, setCatalog] = useState({}),
    [adding, add] = useState(false),
    [cooldown, setCooldown] = useState(0);
  useEffect(() => {
    if (!cooldown) return;
    const t = setTimeout(() => setCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);
  useEffect(() => {
    if (!sessionToken) return;
    let active = true;
    let pending = false;
    async function refresh() {
      if (pending || (AppState.currentState && AppState.currentState !== 'active')) return;
      pending = true;
      try {
        const rows = await request(prefix + '/owners/alerts', {}, sessionToken);
        if (active) {
          setInbox(rows);
          setInboxUnavailable(false);
        }
      } catch {
        if (active) setInboxUnavailable(true);
      } finally {
        pending = false;
      }
    }
    refresh();
    const interval = setInterval(refresh, 30000);
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'active') refresh();
    });
    return () => {
      active = false;
      clearInterval(interval);
      subscription.remove();
    };
  }, [sessionToken, request]);
  const locked = useRef(false);
  function reset() {
    setPassword('');
    setMethod('password');
    setShowVehicleSearch(false);
    setInbox([]);
    setInboxUnavailable(false);
    setMode('sign_in');
    setLoginAddress('');
    add(false);
    setEmailCode('');
    setEmailSent(false);
    setCooldown(0);
    setClaims([]);
    setSession(null);
    setOtp('');
    setSent(false);
    setForm({});
    setPlans([]);
    setCars([]);
    setProfile(null);
    setCar(null);
    setAlerts([]);
    setPlan(null);
    setFound(null);
    setPayment(null);
    setConfirm('');
    scan(false);
    setTab('Garage');
    msg('');
  }
  const call = (path, options = {}) => request(path, options, session?.token, reset);
  const api = (path, options = {}) => call(prefix + path, options);
  const work = useCallback(
    async (fn) => {
      if (locked.current) return;
      locked.current = true;
      setBusy(true);
      msg('');
      try {
        await fn();
      } catch (e) {
        msg(e.message || 'Request failed.');
      } finally {
        locked.current = false;
        setBusy(false);
      }
    },
    [msg, setBusy],
  );
  const set = (k, v) => {
    setForm((prev) => ({ ...prev, [k]: v }));
    if (k === 'plate_number') {
      setFound(null);
      setCar(null);
      setPayment(null);
      setAlerts([]);
    }
  };
  function field(k, label = title(k), numeric = false) {
    return (
      <View key={k}>
        <Text style={s.label}>{label}</Text>
        <VnsInput
          style={s.input}
          accessibilityLabel={label}
          editable={!busy}
          value={String(form[k] ?? '')}
          onChangeText={(v) => set(k, v)}
          keyboardType={numeric ? 'numeric' : 'default'}
          autoCapitalize="none"
        />
      </View>
    );
  }
  function options(k, values) {
    return (
      <View>
        <Text style={s.label}>{title(k)}</Text>
        <View style={s.wrap}>
          {values.map((v) => (
            <VnsButton
              key={v}
              variant={form[k] === v ? 'primary' : 'secondary'}
              selected={form[k] === v}
              label={title(v.toLowerCase())}
              disabled={busy}
              onPress={() => {
                set(k, v);
                if (k === 'brand_name') set('model_name', '');
              }}
            />
          ))}
        </View>
      </View>
    );
  }
  /** @param {boolean|string} quiet */
  const act = (label, fn, quiet = false, disabled = false, icon = null) => (
    <VnsButton
      key={label}
      label={label}
      variant={typeof quiet === 'string' ? quiet : quiet ? 'secondary' : 'primary'}
      disabled={disabled || busy}
      icon={icon}
      onPress={() => work(fn)}
    />
  );
  async function visit(page, token = session.token) {
    const get = (path) => request(prefix + path, {}, token, reset);
    setShowVehicleSearch(false);
    add(false);
    setEmailCode('');
    setEmailSent(false);
    setTab(page);
    setConfirm('');
    setCar(null);
    setAlerts([]);
    setFound(null);
    setPayment(null);
    setPlan(null);
    setForm({});
    if (page === 'Alerts') {
      setInbox(await get('/owners/alerts'));
      setInboxUnavailable(false);
    } else if (page === 'Claims') {
      setClaims(await get('/vehicles/claims'));
    } else if (page === 'Profile') {
      const p = await get('/owners/profile');
      setProfile(p);
      setForm(Object.fromEntries(profileKeys.map((k) => [k, p[k] || ''])));
    } else if (page === 'Garage') {
      const [vehicles, list, choices] = await Promise.all([
        get('/vehicles'),
        get('/plans?status=ACTIVE'),
        get('/vehicles/catalog'),
      ]);
      setCatalog(choices);
      setCars(vehicles);
      setPlans(list);
    } else if (page === 'Plans') {
      setPlans(await get(session.me.is_admin ? '/plans/admin/list' : '/plans?status=ACTIVE'));
    }
  }
  async function vehicle(number) {
    const v = await api('/vehicles/by-number/' + enc(number));
    setCar(v);
    setAlerts([]);
    setPayment(null);
    setConfirm('');
  }
  async function showPlan(id) {
    const p = session.me.is_admin
      ? plans.find((item) => item.plan_id === id)
      : await api('/plans/' + enc(id));
    setPlan(p);
    setForm(p);
    setConfirm('');
  }
  function changeLoginMode(nextMode) {
    if (busy || nextMode === mode) return;
    setPassword('');
    setMethod('password');
    setMode(nextMode);
    setLoginAddress('');
    setSent(false);
    setOtp('');
    setCooldown(0);
    msg('');
  }
  async function openSession(result) {
    const token = result.access_token;
    setPassword('');
    setOtp('');
    const me = await request(prefix + '/auth/me', {}, token);
    setSession({ token, me });
    await visit(me.profile_complete ? 'Garage' : 'Profile', token);
  }
  const inboxCount = inbox.length > 50 ? '50+' : String(inbox.length);
  const authenticated = !!session;
  if (scanning && authenticated)
    return (
      <Scanner
        call={call}
        back={() => scan(false)}
        onPlateSelected={(p) => {
          set('plate_number', p);
          setFound(null);
          scan(false);
        }}
      />
    );
  const heading = authenticated
    ? adding
      ? 'Register a vehicle'
      : tab === 'Profile' && !session.me.profile_complete
        ? 'Complete your profile'
        : tab
    : legacy
      ? 'Recover your account'
      : guestLookup
        ? 'Find a vehicle'
        : mode === 'sign_up'
          ? 'Create your account'
          : mode === 'set_password'
            ? 'Add a password'
            : 'Sign in to VNS';
  const showNavigation = authenticated && session.me.profile_complete && !adding;
  const addVehicle = () => {
    setCar(null);
    msg('');
    add(true);
  };
  return (
    <SafeAreaView style={s.safe}>
      <View style={s.header}>
        <View style={[s.headerInner, wide && s.widePadding]}>
          <VnsBrand />
          {showNavigation &&
            session.me.is_admin &&
            act('Claims', () => visit('Claims'), 'text', false, 'shield-checkmark-outline')}
        </View>
      </View>
      {showNavigation && (
        <View style={s.navigation}>
          <View style={[s.navInner, wide && s.widePadding]}>
            {navigation.map(([label, icon]) => (
              <Tab
                key={label}
                label={label}
                icon={icon}
                count={label === 'Alerts' && inbox.length ? inboxCount : null}
                width={wide}
                selected={tab === label}
                onPress={() => work(() => visit(label))}
              />
            ))}
          </View>
        </View>
      )}
      <ScrollView
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={[s.page, wide && s.widePadding, !authenticated && s.authPage]}
      >
        <View style={s.pageHeading}>
          <View style={s.headingText}>
            <Text accessibilityRole="header" style={[s.title, wide && s.wideTitle]}>
              {heading}
            </Text>
            {!authenticated && !guestLookup && (
              <Text style={s.subtitle}>
                {legacy
                  ? 'Use the mobile number on your existing account.'
                  : choosingPassword
                    ? 'Choose a passphrase, then verify your email.'
                    : passwordLogin
                      ? 'Enter your email and password to continue.'
                      : 'Get a one-time sign-in code by email.'}
              </Text>
            )}
            {!authenticated && guestLookup && (
              <Text style={s.subtitle}>Enter the vehicle registration number.</Text>
            )}
            {authenticated && tab === 'Garage' && !adding && (
              <Text style={s.subtitle}>Manage your registrations and check ownership status.</Text>
            )}
            {authenticated && tab === 'Lookup' && (
              <Text style={s.subtitle}>Search by plate number or scan a photo.</Text>
            )}
          </View>
          {authenticated &&
            tab === 'Garage' &&
            !adding &&
            cars.length > 0 &&
            act('Add vehicle', addVehicle, false, false, 'add-outline')}
        </View>
        {showNavigation && tab !== 'Alerts' && inbox.length > 0 && (
          <View accessibilityLiveRegion="polite" style={s.alertBanner}>
            {act(
              'View pending vehicle alerts (' + inboxCount + ')',
              () => visit('Alerts'),
              'text',
              false,
              'notifications-outline',
            )}
          </View>
        )}
        <View style={[s.card, !authenticated && s.authCard]}>
          {!authenticated && (
            <VnsButton
              label={guestLookup ? 'Back to sign in' : 'Find a vehicle'}
              variant="secondary"
              onPress={() => {
                setGuestLookup(!guestLookup);
                setFound(null);
                setForm({});
              }}
            />
          )}
          {voiceSupported && authenticated && (
            <VoiceCalls key={sessionToken} request={request} token={sessionToken} />
          )}
          {!voiceSupported && authenticated && tab === 'Garage' && (
            <Text style={s.subtitle}>{unavailableReason}</Text>
          )}
          {!authenticated && !guestLookup && (
            <>
              {!legacy && mode !== 'set_password' && (
                <View style={s.loginTabs}>
                  <Tab
                    label="Sign in"
                    icon="log-in-outline"
                    selected={mode === 'sign_in'}
                    onPress={() => changeLoginMode('sign_in')}
                  />
                  <Tab
                    label="Sign up"
                    icon="person-add-outline"
                    selected={mode === 'sign_up'}
                    onPress={() => changeLoginMode('sign_up')}
                  />
                </View>
              )}
              <View style={s.field}>
                <Text style={s.label}>{legacy ? 'Indian mobile number' : 'Email address'}</Text>
                <VnsInput
                  accessibilityLabel={legacy ? 'Indian mobile number' : 'Email address'}
                  editable={!busy}
                  keyboardType={legacy ? 'phone-pad' : 'email-address'}
                  autoCapitalize="none"
                  placeholder={legacy ? '10-digit mobile number' : 'you@example.com'}
                  autoComplete={legacy ? 'tel' : 'email'}
                  value={loginAddress}
                  onChangeText={(value) => {
                    setLoginAddress(value);
                    setSent(false);
                    setOtp('');
                  }}
                />
              </View>
              {(choosingPassword || passwordLogin) && (
                <View style={s.field}>
                  <Text style={s.label}>{choosingPassword ? 'New password' : 'Password'}</Text>
                  <VnsInput
                    accessibilityLabel={choosingPassword ? 'New password' : 'Password'}
                    secureTextEntry
                    editable={!busy}
                    autoCapitalize="none"
                    autoCorrect={false}
                    autoComplete={choosingPassword ? 'new-password' : 'current-password'}
                    value={password}
                    onChangeText={setPassword}
                  />
                  {choosingPassword && (
                    <Text style={s.label}>
                      Use 15–128 characters. Several unrelated words work well. Avoid common
                      passwords and your email address.
                    </Text>
                  )}
                </View>
              )}
              {passwordLogin &&
                act(
                  'Sign in with password',
                  async () => {
                    await openSession(
                      await api(
                        '/auth/email/password',
                        json('POST', { email: loginAddress.trim(), password }),
                      ),
                    );
                  },
                  false,
                  !loginAddress.trim() || !password,
                )}
              {sent && (
                <View style={s.field}>
                  <Text style={s.label}>Verification code</Text>
                  <VnsInput
                    accessibilityLabel="Verification code"
                    value={otp}
                    editable={!busy}
                    keyboardType="number-pad"
                    autoComplete="one-time-code"
                    maxLength={6}
                    onChangeText={setOtp}
                  />
                  {act(
                    mode === 'sign_up'
                      ? 'Verify and create account'
                      : mode === 'set_password'
                        ? 'Verify and save password'
                        : 'Verify and sign in',
                    async () => {
                      await openSession(
                        await api(
                          loginPath + '/verify',
                          json('POST', {
                            ...loginBody,
                            code: otp,
                            ...(choosingPassword ? { password } : {}),
                          }),
                        ),
                      );
                    },
                    false,
                    !/^[0-9]{6}$/.test(otp) || (choosingPassword && !validLength),
                  )}
                </View>
              )}
              {!passwordLogin &&
                act(
                  sent
                    ? cooldown
                      ? 'Resend in ' + cooldown + 's'
                      : 'Resend code'
                    : 'Request code',
                  async () => {
                    await api(loginPath + '/request', json('POST', loginBody));
                    setSent(true);
                    setOtp('');
                    setCooldown(30);
                    msg(
                      legacy
                        ? 'Enter the code sent to your mobile number.'
                        : 'Check your inbox for the six-digit code.',
                    );
                  },
                  sent ? 'text' : false,
                  !loginAddress.trim() ||
                    (choosingPassword && !validLength) ||
                    (sent && cooldown > 0),
                  sent ? null : 'arrow-forward-outline',
                )}
              {mode === 'sign_in' &&
                act(
                  passwordLogin ? 'Use an email code' : 'Use a password',
                  () => {
                    setMethod(passwordLogin ? 'code' : 'password');
                    setPassword('');
                    setSent(false);
                    setOtp('');
                  },
                  'secondary',
                )}
              {mode === 'sign_in' &&
                !passwordLogin &&
                act(
                  'Add a password to my account',
                  () => {
                    setMode('set_password');
                    setSent(false);
                    setOtp('');
                  },
                  'text',
                )}
              {mode === 'set_password' &&
                act(
                  'Back to sign in',
                  () => {
                    setMode('sign_in');
                    setSent(false);
                    setOtp('');
                    setPassword('');
                  },
                  'text',
                )}
              {legacy &&
                !sent &&
                loginAddress.trim().length > 0 &&
                act('Enter a code I already have', () => setSent(true), 'text')}
              {legacy
                ? act(
                    'Back to email sign-in',
                    () => changeLoginMode('sign_in'),
                    'text',
                    false,
                    'arrow-back-outline',
                  )
                : mode === 'sign_in' &&
                  act('Recover an existing phone account', () => changeLoginMode('legacy'), 'text')}
            </>
          )}
          {authenticated && tab === 'Alerts' && (
            <>
              <Text style={s.sub}>Vehicle alerts</Text>
              {inboxUnavailable && (
                <Text style={s.label}>Could not refresh alerts. Try again.</Text>
              )}
              {act('Refresh alerts', () => visit('Alerts'), 'text', false, 'refresh-outline')}
              {!inbox.length && !inboxUnavailable && (
                <Text style={s.label}>No pending vehicle alerts.</Text>
              )}
              {inbox.slice(0, 50).map((item) => (
                <View key={item.alert_id} style={s.section}>
                  <Info
                    data={{
                      registration: item.plate_number,
                      alert_type: item.alert_type,
                      severity: item.severity,
                      message: item.message,
                    }}
                  />
                  <View style={s.wrap}>
                    {['resolve', 'reject'].map((action) =>
                      act(
                        title(action) + ' alert',
                        async () => {
                          await api('/owners/alerts/' + item.alert_id + '/' + action, {
                            method: 'POST',
                          });
                          setInbox(await api('/owners/alerts'));
                        },
                        true,
                      ),
                    )}
                  </View>
                </View>
              ))}
            </>
          )}
          {authenticated && tab === 'Garage' && !adding && (
            <>
              <View style={s.section}>
                <Text accessibilityRole="header" style={s.sub}>
                  My vehicles
                </Text>
                {!cars.length && (
                  <View style={s.empty}>
                    <Ionicons name="car-outline" size={24} color={colors.accent} />
                    <Text style={s.label}>Add a vehicle to track its registration and alerts.</Text>
                    {act('Add vehicle', addVehicle, false, false, 'add-outline')}
                  </View>
                )}
                {cars.map((v) => (
                  <Pressable
                    key={v.vehicle_id}
                    accessibilityRole="button"
                    accessibilityLabel={v.plate_number}
                    accessibilityState={{ selected: car?.vehicle_id === v.vehicle_id }}
                    onPress={() => work(() => vehicle(v.plate_number))}
                    onFocus={() => setFocusedVehicle(v.vehicle_id)}
                    onBlur={() => setFocusedVehicle(null)}
                    style={({ pressed }) => [
                      s.vehicleRow,
                      car?.vehicle_id === v.vehicle_id && s.vehicleSelected,
                      pressed && s.tabHover,
                      focusedVehicle === v.vehicle_id && controls.focused,
                    ]}
                  >
                    <View style={s.vehicleInfo}>
                      <PlateNumber value={v.plate_number} />
                      <Text style={s.label}>
                        {title(v.brand_name.toLowerCase())} {title(v.model_name.toLowerCase())}
                      </Text>
                      <Text style={s.vehicleStatus}>
                        {statusLabel[v.verification_status] || v.verification_status}
                      </Text>
                    </View>
                    <Ionicons name="chevron-forward-outline" size={20} color={colors.accent} />
                  </Pressable>
                ))}
                {cars.length > 0 &&
                  act(
                    showVehicleSearch ? 'Hide registration search' : 'Find by registration',
                    () => setShowVehicleSearch((current) => !current),
                    'text',
                    false,
                    'search-outline',
                  )}
                {showVehicleSearch && (
                  <View style={s.section}>
                    {field('plate_number', 'Registration number')}
                    <View style={s.wrap}>
                      {act(
                        'Find my vehicle',
                        () => vehicle(form.plate_number),
                        false,
                        !form.plate_number,
                      )}
                      {act('Scan a plate', () => scan(true), true, false, 'camera-outline')}
                    </View>
                  </View>
                )}
              </View>
              {car && (
                <>
                  <Info
                    data={{
                      registration: car.plate_number,
                      brand: car.brand_name,
                      model: car.model_name,
                      plan: car.plan_name,
                      price: car.plan_price == null ? null : inr(car.plan_price),
                      verification: statusLabel[car.verification_status] || car.verification_status,
                      subscription:
                        car.subscription_status && title(car.subscription_status.toLowerCase()),
                      expires: car.expires_at
                        ? new Date(car.expires_at).toLocaleDateString()
                        : null,
                    }}
                  />
                  {session.me.phone &&
                    act(
                      car.share_contact
                        ? 'Withdraw contact sharing'
                        : 'Allow contact sharing on verified Free plan',
                      async () => {
                        await api(
                          '/vehicles/' + car.vehicle_id + '/contact',
                          json('PATCH', { share_contact: !car.share_contact }),
                        );
                        await vehicle(car.plate_number);
                      },
                      true,
                    )}
                  {act(
                    'View vehicle alerts',
                    async () => {
                      const a = await api('/owners/vehicles/' + car.vehicle_id + '/alerts');
                      setAlerts(a);
                      if (!a.length) msg('No alerts for this vehicle.');
                    },
                    true,
                  )}
                  {alerts.map((a) => (
                    <View key={a.alert_id}>
                      <Info
                        data={{
                          alert_type: a.alert_type,
                          message: a.message,
                          severity: a.severity,
                          status: a.status,
                        }}
                      />
                      {a.status === 'PENDING' &&
                        ['resolve', 'reject'].map((action) =>
                          act(
                            title(action) + ' alert',
                            async () => {
                              await api('/owners/alerts/' + a.alert_id + '/' + action, {
                                method: 'POST',
                              });
                              setAlerts(
                                await api('/owners/vehicles/' + car.vehicle_id + '/alerts'),
                              );
                            },
                            true,
                          ),
                        )}
                    </View>
                  ))}
                  {car.subscription_status === 'PENDING' &&
                    act('Resume checkout', async () =>
                      setPayment(
                        await api(
                          '/payments/links',
                          json('POST', { subscription_id: car.subscription_id }),
                        ),
                      ),
                    )}
                  {payment && (
                    <>
                      <Info
                        data={{
                          amount: inr(payment.amount),
                          expires: payment.expires_at
                            ? new Date(payment.expires_at).toLocaleDateString()
                            : null,
                        }}
                      />
                      {act(
                        'View payment return page',
                        async () => {
                          await api('/payments/success');
                          msg(
                            'Return page reached. Refresh the vehicle to check the confirmed subscription status.',
                          );
                        },
                        true,
                      )}
                      {!payment.payment_url.startsWith('https://mock-pay.local/') &&
                        payment.payment_url.startsWith('https://') &&
                        act('Open payment provider', () => Linking.openURL(payment.payment_url))}
                    </>
                  )}
                  {act(
                    confirm === car.vehicle_id ? 'Confirm vehicle removal' : 'Remove vehicle',
                    async () => {
                      if (confirm !== car.vehicle_id) {
                        setConfirm(car.vehicle_id);
                        return;
                      }
                      await api('/vehicles/' + car.vehicle_id, { method: 'DELETE' });
                      await visit('Garage');
                      msg('Vehicle removed.');
                    },
                    'danger',
                  )}
                </>
              )}
            </>
          )}
          {authenticated && tab === 'Garage' && adding && (
            <Registration
              catalog={catalog}
              plans={plans}
              reloadPlans={async () => setPlans(await api('/plans?status=ACTIVE'))}
              call={call}
              api={api}
              act={act}
              Scanner={Scanner}
              busy={busy}
              cancel={() => add(false)}
              done={async (v) => {
                add(false);
                setCars((previous) => [...previous, v]);
                setCar({
                  ...v,
                  plan_name: plans.find((p) => p.plan_id === v.plan_id)?.plan_name,
                  plan_price: plans.find((p) => p.plan_id === v.plan_id)?.price,
                });
                msg('Vehicle registered.');
              }}
            />
          )}
          {((authenticated && tab === 'Lookup') || (!authenticated && guestLookup)) && (
            <>
              {field('plate_number', 'Registration number')}
              <View style={s.wrap}>
                {act(
                  'Look up vehicle',
                  async () => {
                    setFound(null);
                    const lookup = authenticated ? '/public/vehicles/' : '/calls/lookup/';
                    const result = await api(lookup + enc(form.plate_number));
                    setFound({ ...result, lookupPlate: result.plate_number ?? form.plate_number });
                  },
                  false,
                  !form.plate_number,
                  'search-outline',
                )}
                {authenticated &&
                  act('Scan a plate', () => scan(true), true, false, 'camera-outline')}
              </View>
              {found && (
                <>
                  <Info
                    data={{
                      registration: found.lookupPlate,
                      brand: found.brand_name,
                      model: found.model_name,
                      verification: 'Verified',
                      owner: found.owner?.name,
                      phone: found.owner?.phone,
                    }}
                  />
                  {(!authenticated || found.can_call) && (
                    voiceSupported
                      ? <VoiceCalls key={found.lookupPlate} request={request} plate={found.lookupPlate} />
                      : <Text style={s.subtitle}>{unavailableReason}</Text>
                  )}
                  {authenticated && (
                    <>
                      <Text style={s.sub}>Report an alert</Text>
                      {options('alert_type', ['ACCIDENT', 'ILLEGAL_PARKING'])}
                      {options('severity', ['MINOR', 'MODERATE', 'SEVERE'])}
                      {field('message', 'Message (optional)')}
                      {act(
                        'Send alert',
                        async () => {
                          await api(
                            '/public/alerts',
                            json('POST', {
                              plate_number: form.plate_number,
                              alert_type: form.alert_type,
                              severity: form.severity,
                              message: form.message || null,
                            }),
                          );
                          setFound(null);
                          msg("Alert added to the owner's Garage.");
                        },
                        false,
                        !form.alert_type || !form.severity,
                      )}
                    </>
                  )}
                </>
              )}
            </>
          )}
          {authenticated && tab === 'Claims' && (
            <>
              <Text style={s.sub}>Ownership review</Text>
              <Text style={s.label}>
                Check the registration certificate and claimant identity before approving. Reject a
                disputed claim to suspend publication.
              </Text>
              {!claims.length && <Text>No pending claims.</Text>}
              {claims.map((c) => (
                <View key={c.vehicle_id}>
                  <Info
                    data={{ plate: c.plate_number, name: c.name, phone: c.phone, email: c.email }}
                  />
                  {['VERIFIED', 'REJECTED'].map((decision) =>
                    act(
                      decision === 'VERIFIED' ? 'Approve claim' : 'Reject claim',
                      async () => {
                        await api(
                          '/vehicles/' + c.vehicle_id + '/review',
                          json('PATCH', { decision }),
                        );
                        await visit('Claims');
                      },
                      true,
                    ),
                  )}
                </View>
              ))}
              {field('vehicle_id', 'Previously reviewed vehicle ID')}
              {act(
                'Suspend disputed claim',
                async () => {
                  await api(
                    '/vehicles/' + enc(form.vehicle_id) + '/review',
                    json('PATCH', { decision: 'REJECTED' }),
                  );
                  await visit('Claims');
                },
                true,
                !form.vehicle_id,
              )}
            </>
          )}
          {authenticated && tab === 'Profile' && (
            <>
              <Info data={{ phone: session.me.phone }} />
              {profile && (
                <>
                  {profileKeys.map((k) =>
                    k === 'email' && profile.email_verified && !profile.phone ? (
                      <Info key={k} data={{ email: profile.email }} />
                    ) : (
                      field(k)
                    ),
                  )}
                  {act(
                    profile.is_profile_complete ? 'Save profile' : 'Create profile',
                    async () => {
                      const p = await api(
                        '/owners/profile',
                        json(
                          profile.is_profile_complete ? 'PATCH' : 'POST',
                          Object.fromEntries(profileKeys.map((k) => [k, form[k]])),
                        ),
                      );
                      setProfile(p);
                      setEmailSent(false);
                      setEmailCode('');
                      setSession({ ...session, me: { ...session.me, profile_complete: true } });
                      if (!profile.is_profile_complete) {
                        await visit('Garage');
                        add(true);
                      }
                      msg('Profile saved.');
                    },
                  )}
                  {profile.email && (
                    <View style={{ gap: 8 }}>
                      <Text style={s.label}>
                        {profile.email_verified ? 'Email verified' : 'Email verification pending'}
                      </Text>
                      {form.email !== profile.email ? (
                        <Text style={s.label}>Save the new address before verifying it.</Text>
                      ) : (
                        !profile.email_verified && (
                          <>
                            {act(
                              emailSent ? 'Resend email code' : 'Send email code',
                              async () => {
                                await api('/owners/profile/email/request', { method: 'POST' });
                                setEmailCode('');
                                setEmailSent(true);
                                msg('Check your email for the verification code.');
                              },
                              true,
                            )}
                            {emailSent && (
                              <>
                                <Text style={s.label}>Email verification code</Text>
                                <VnsInput
                                  accessibilityLabel="Email verification code"
                                  style={s.input}
                                  keyboardType="number-pad"
                                  autoComplete="one-time-code"
                                  maxLength={6}
                                  editable={!busy}
                                  value={emailCode}
                                  onChangeText={setEmailCode}
                                />
                                {act(
                                  'Verify email',
                                  async () => {
                                    const p = await api(
                                      '/owners/profile/email/verify',
                                      json('POST', { code: emailCode }),
                                    );
                                    setProfile(p);
                                    setEmailSent(false);
                                    setEmailCode('');
                                    msg('You can now sign in with your verified email.');
                                  },
                                  false,
                                  !/^[0-9]{6}$/.test(emailCode),
                                )}
                              </>
                            )}
                          </>
                        )
                      )}
                    </View>
                  )}
                  <ProfilePassword
                    key={profile.email}
                    profile={profile}
                    api={api}
                    act={act}
                    busy={busy}
                    styles={s}
                    saved={(token, changed) => {
                      setSession({ ...session, token });
                      setProfile({ ...profile, has_password: true });
                      msg(
                        changed
                          ? 'Password changed. Other sessions have been signed out.'
                          : 'Password saved. You can now sign in with your email and password.',
                      );
                    }}
                  />
                </>
              )}
              {act(
                'Check service status',
                async () => {
                  const [a, b] = await Promise.all([call('/health'), call('/health/db')]);
                  msg('Service ' + a.status + ' · Database ' + b.db);
                },
                true,
              )}
              {act('Sign out', reset, true)}
            </>
          )}
          {authenticated && tab === 'Plans' && (
            <>
              <Text style={s.sub}>Subscription plans</Text>
              {plans.length === 1 && <Text>{plans[0].plan_name} is the only available plan.</Text>}
              {plans.map((p) => (
                <View key={p.plan_id}>
                  {act(p.plan_name + ' - ' + inr(p.price), () => showPlan(p.plan_id), true)}
                  {!!p.description && <Text>{p.description}</Text>}
                </View>
              ))}
              {!plans.length && <Text style={s.label}>No plans available.</Text>}
              {plan && (
                <Info
                  data={{
                    name: plan.plan_name,
                    price: inr(plan.price),
                    description: plan.description,
                  }}
                />
              )}
              {session.me.is_admin && (
                <>
                  {act(
                    'New plan',
                    () => {
                      setPlan(null);
                      setForm({ status: 'ACTIVE' });
                      setConfirm('');
                    },
                    true,
                  )}
                  {!plan && field('plan_id')}
                  {field('plan_name')}
                  {!plan && options('plan_type', ['FREE', 'MASKED', 'PREMIUM'])}
                  {field('price', 'Price (₹)', true)}
                  {field('description')}
                  {options('status', ['ACTIVE', 'INACTIVE'])}
                  {act(plan ? 'Save plan' : 'Create plan', async () => {
                    const body = {
                      plan_name: form.plan_name,
                      price: form.price,
                      description: form.description || null,
                      status: form.status || 'ACTIVE',
                    };
                    if (!plan)
                      Object.assign(body, { plan_id: form.plan_id, plan_type: form.plan_type });
                    await api(
                      '/plans' + (plan ? '/' + enc(plan.plan_id) : ''),
                      json(plan ? 'PATCH' : 'POST', body),
                    );
                    await visit('Plans');
                    msg('Plan saved.');
                  })}
                  {plan &&
                    act(
                      confirm === plan.plan_id ? 'Confirm plan removal' : 'Remove plan',
                      async () => {
                        if (confirm !== plan.plan_id) {
                          setConfirm(plan.plan_id);
                          return;
                        }
                        await api('/plans/' + enc(plan.plan_id), { method: 'DELETE' });
                        await visit('Plans');
                      },
                      true,
                    )}
                </>
              )}
            </>
          )}
        </View>
        {busy && (
          <Text accessibilityLiveRegion="polite" style={s.feedback}>
            Working…
          </Text>
        )}
        {!!message && (
          <Text accessibilityLiveRegion="polite" style={s.feedback}>
            {message}
          </Text>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}
const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.background },
  header: {
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
    backgroundColor: colors.surface,
  },
  headerInner: {
    alignSelf: 'center',
    width: '100%',
    maxWidth: 1040,
    minHeight: 64,
    paddingHorizontal: 16,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 8,
  },
  navigation: {
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
    backgroundColor: colors.surface,
  },
  navInner: {
    alignSelf: 'center',
    width: '100%',
    maxWidth: 1040,
    paddingHorizontal: 12,
    flexDirection: 'row',
  },
  tab: {
    flex: 1,
    minWidth: 48,
    minHeight: 54,
    paddingHorizontal: 4,
    paddingVertical: 4,
    gap: 3,
    alignItems: 'center',
    justifyContent: 'center',
    borderBottomWidth: 2,
    borderBottomColor: 'transparent',
  },
  tabWide: { flex: 0, minHeight: 52, flexDirection: 'row', paddingHorizontal: 18, gap: 8 },
  tabSelected: { borderBottomColor: colors.accent, backgroundColor: colors.accentSurface },
  tabHover: { backgroundColor: colors.mutedSurface },
  tabText: { fontSize: 12, color: colors.muted, textAlign: 'center', fontWeight: '500' },
  tabTextSelected: { color: colors.accent, fontWeight: '600' },
  page: {
    width: '100%',
    maxWidth: 1040,
    alignSelf: 'center',
    paddingHorizontal: 16,
    paddingTop: 24,
    paddingBottom: 48,
    gap: 20,
  },
  widePadding: { paddingHorizontal: 32 },
  authPage: { maxWidth: 488, paddingTop: 40 },
  pageHeading: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 16,
  },
  headingText: { maxWidth: 600, flexShrink: 1, gap: 6 },
  title: { fontSize: 32, fontWeight: '600', letterSpacing: -0.7, color: colors.ink },
  wideTitle: { fontSize: 40 },
  subtitle: { fontSize: 15, lineHeight: 22, color: colors.muted },
  sub: { fontSize: 19, fontWeight: '600', color: colors.ink },
  card: {
    padding: 16,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 12,
    backgroundColor: colors.surface,
    gap: 16,
  },
  authCard: { padding: 20 },
  field: { gap: 6 },
  loginTabs: {
    flexDirection: 'row',
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
    marginBottom: 4,
  },
  section: { gap: 12 },
  empty: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    padding: 16,
    gap: 12,
    alignItems: 'flex-start',
    backgroundColor: colors.mutedSurface,
  },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  label: { fontSize: 14, lineHeight: 20, color: colors.muted },
  input: { marginTop: 4 },
  line: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    gap: 16,
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  summary: { paddingHorizontal: 12, backgroundColor: colors.mutedSurface, borderRadius: 8 },
  value: { flex: 1, textAlign: 'right', color: colors.ink, fontSize: 14, lineHeight: 20 },
  feedback: {
    padding: 12,
    color: colors.accent,
    backgroundColor: colors.accentSurface,
    borderRadius: 8,
    fontSize: 14,
  },
  alertBanner: { backgroundColor: colors.warningSurface, borderRadius: 8, paddingHorizontal: 8 },
  vehicleRow: {
    padding: 12,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
    minHeight: 76,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    backgroundColor: colors.surface,
  },
  vehicleSelected: { borderColor: colors.accent, backgroundColor: colors.accentSurface },
  vehicleInfo: { gap: 4, flexShrink: 1 },
  vehicleStatus: { color: colors.accent, fontSize: 13, fontWeight: '500' },
});
