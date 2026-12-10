import React, { useState } from 'react';
import { Text, View } from 'react-native';
import { VnsInput } from './ui';

export default function ProfilePassword({ profile, api, act, busy, saved, styles }) {
  const [editing, setEditing] = useState(false);
  const [current, setCurrent] = useState('');
  const [replacement, setReplacement] = useState('');
  const [code, setCode] = useState('');
  const [sent, setSent] = useState(false);
  const changing = profile.has_password;
  const length = Array.from(replacement.normalize('NFC')).length;
  const enrollment = { email: profile.email, purpose: 'set_password' };
  const post = (path, data) =>
    api(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
  function close() {
    setEditing(false);
    setCurrent('');
    setReplacement('');
    setCode('');
    setSent(false);
  }
  async function save() {
    const result = changing
      ? await post('/auth/password/change', {
          current_password: current,
          new_password: replacement,
        })
      : await post('/auth/password/set', { ...enrollment, code, password: replacement });
    close();
    saved(result.access_token, changing);
  }
  return (
    <View style={styles.field}>
      <Text style={styles.sub}>Password</Text>
      {!profile.email_verified ? (
        <Text style={styles.label}>
          Save and verify your email above to set a password for this account.
        </Text>
      ) : !editing ? (
        act(changing ? 'Change password' : 'Set password', () => setEditing(true), 'secondary')
      ) : (
        <>
          {changing && (
            <>
              <Text style={styles.label}>Current password</Text>
              <VnsInput
                accessibilityLabel="Current password"
                secureTextEntry
                autoComplete="current-password"
                autoCapitalize="none"
                autoCorrect={false}
                editable={!busy}
                value={current}
                onChangeText={setCurrent}
              />
            </>
          )}
          <Text style={styles.label}>New password</Text>
          <VnsInput
            accessibilityLabel="New password"
            secureTextEntry
            autoComplete="new-password"
            autoCapitalize="none"
            autoCorrect={false}
            editable={!busy}
            value={replacement}
            onChangeText={setReplacement}
          />
          <Text style={styles.label}>
            Use 15–128 characters. Several unrelated words work well.
          </Text>
          {!changing && (
            <>
              <Text style={styles.label}>
                Confirm this change with a code sent to {profile.email}.
              </Text>
              {act(
                sent ? 'Resend password code' : 'Send password code',
                async () => {
                  await post('/auth/email/otp/request', enrollment);
                  setSent(true);
                  setCode('');
                },
                'secondary',
              )}
              {sent && (
                <>
                  <Text style={styles.label}>Password setup code</Text>
                  <VnsInput
                    accessibilityLabel="Password setup code"
                    keyboardType="number-pad"
                    autoComplete="one-time-code"
                    maxLength={6}
                    editable={!busy}
                    value={code}
                    onChangeText={setCode}
                  />
                </>
              )}
            </>
          )}
          {act(
            'Save password',
            save,
            false,
            length < 15 || length > 128 || (changing ? !current : !/^\d{6}$/.test(code)),
          )}
          {act('Cancel', close, 'text')}
        </>
      )}
    </View>
  );
}
