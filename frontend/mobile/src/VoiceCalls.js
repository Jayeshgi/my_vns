import React, { useEffect, useRef, useState } from 'react';
import { AppState, Text, View } from 'react-native';
import { colors, VnsButton } from './ui';

import { Room, RoomEvent, startAudio, stopAudio, attachPlayback } from './voiceMedia';
export { voiceSupported, unavailableReason } from './voiceMedia';
const path = '/api/v1/calls';
const terminal = ['ENDED', 'REJECTED', 'MISSED'];

export default function VoiceCalls({ request, token = undefined, plate = undefined }) {
  const [call, setCall] = useState(null);
  const [connected, setConnected] = useState(false);
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState('');
  const [incomingUnavailable, setIncomingUnavailable] = useState(false);
  const [busy, setBusy] = useState(false);
  const [playbackBlocked, setPlaybackBlocked] = useState(false);
  const roomRef = useRef(null);
  const inFlight = useRef(false);
  const id = call?.id;
  const guestKey = call?.guest_key;
  const status = call?.status;

  useEffect(() => {
    if (!id) return;
    return () => {
      void request(
        path + '/' + id + '/end',
        { method: 'POST', headers: guestKey ? { 'X-Call-Key': guestKey } : {} },
        token,
      ).catch(() => {});
    };
  }, [request, token, id, guestKey]);

  useEffect(() => {
    if ((!id && !token) || (id && terminal.includes(status))) return;
    let active = true;
    let pending = false;
    const poll = async () => {
      if (pending || AppState.currentState !== 'active') return;
      pending = true;
      try {
        const next = await request(
          id ? path + '/' + id + '/status' : path + '/incoming',
          { headers: guestKey ? { 'X-Call-Key': guestKey } : {} },
          token,
        );
        if (active && !id) setIncomingUnavailable(false);
        if (active && next) {
          setCall((previous) => {
            if (
              terminal.includes(previous?.status) ||
              (previous?.status === 'ACCEPTED' && next.status === 'RINGING')
            )
              return previous;
            return { ...next, guest_key: guestKey };
          });
        }
      } catch (e) {
        if (active && id) setError(e.message);
        if (active && !id) setIncomingUnavailable(true);
      } finally {
        pending = false;
      }
    };
    poll();
    const timer = setInterval(poll, id ? 1500 : 4000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [request, token, id, guestKey, status]);

  useEffect(() => {
    if (status !== 'ACCEPTED' || !Room) return;
    let active = true;
    let audioStarted = false;
    const room = new Room();
    roomRef.current = room;
    const detach = attachPlayback(room, setPlaybackBlocked);
    const update = () => {
      if (active) setConnected(room.remoteParticipants.size > 0);
    };
    room.on(RoomEvent.ParticipantConnected, update);
    room.on(RoomEvent.ParticipantDisconnected, update);
    room.on(RoomEvent.Reconnecting, () => {
      if (active) setConnected(false);
    });
    room.on(RoomEvent.Reconnected, update);
    room.on(RoomEvent.Disconnected, () => {
      if (active) {
        setConnected(false);
        setError('Audio disconnected. End the call to try again.');
      }
    });
    async function connect() {
      try {
        const data = await request(
          path + '/' + id + '/token',
          {
            method: 'POST',
            headers: guestKey ? { 'X-Call-Key': guestKey } : {},
          },
          token,
        );
        if (!active) return;
        await startAudio();
        if (!active) {
          await stopAudio();
          return;
        }
        audioStarted = true;
        await room.connect(data.url, data.token);
        if (!active) {
          await room.disconnect();
          return;
        }
        await room.localParticipant.setMicrophoneEnabled(true);
        update();
      } catch (e) {
        if (active) setError(e.message);
      }
    }
    connect();
    return () => {
      active = false;
      detach();
      setPlaybackBlocked(false);
      roomRef.current = null;
      void room.disconnect().catch(() => {});
      if (audioStarted) void stopAudio().catch(() => {});
    };
  }, [status, request, id, guestKey, token]);

  async function act(action) {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      if (action === 'dismiss') {
        setCall(null);
        setMuted(false);
        setConnected(false);
        return;
      }
      if (action === 'play') {
        await roomRef.current?.startAudio();
        return;
      }
      if (action === 'mute') {
        if (roomRef.current) {
          await roomRef.current.localParticipant.setMicrophoneEnabled(muted);
          setMuted(!muted);
        }
        return;
      }
      const start = action === 'start';
      const next = await request(
        start ? path : path + '/' + id + '/' + action,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...(guestKey ? { 'X-Call-Key': guestKey } : {}),
          },
          ...(start ? { body: JSON.stringify({ plate_number: plate }) } : {}),
        },
        token,
      );
      setCall({ ...next, guest_key: next.guest_key ?? guestKey });
    } catch (e) {
      setError(e.message);
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  if (!call && !plate) return incomingUnavailable
    ? <Text accessibilityLiveRegion="polite">Unable to check for incoming calls. Check your connection. VNS will retry.</Text>
    : null;
  const button = (label, action, variant = 'primary', icon = null) => (
    <VnsButton label={label} onPress={() => act(action)} disabled={busy} variant={variant} icon={icon} />
  );
  const message = {
    RINGING: guestKey ? 'Call requested. Waiting for the owner to accept…' : 'Incoming call for ' + call?.plate_number,
    ACCEPTED: connected ? 'Call connected' : 'Connecting audio…',
    ENDED: 'Call ended',
    REJECTED: 'Call declined',
    MISSED: 'No answer. The owner needs VNS open on a device that supports calls.',
  }[status];
  return (
    <View style={{ gap: 8 }}>
      {call && (
        <Text style={{ color: colors.ink }} accessibilityLiveRegion="polite">
          {message}
        </Text>
      )}
      {error ? <Text accessibilityLiveRegion="polite">{error}</Text> : null}
      {!call && button('Call owner', 'start', 'danger', 'call')}
      {playbackBlocked && button('Enable call audio', 'play')}
      {status === 'RINGING' && !guestKey && (
        <>
          {button('Accept call', 'accept')}
          {button('Decline call', 'reject', 'secondary')}
        </>
      )}
      {status === 'ACCEPTED' &&
        connected &&
        button(muted ? 'Unmute microphone' : 'Mute microphone', 'mute', 'secondary')}
      {(status === 'ACCEPTED' || (status === 'RINGING' && guestKey)) &&
        button('End call', 'end', 'secondary')}
      {terminal.includes(status) && button('Dismiss', 'dismiss', 'secondary')}
    </View>
  );
}
