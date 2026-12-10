import { Room, RoomEvent, Track } from 'livekit-client';
export { Room, RoomEvent };

export const voiceSupported = !!globalThis.navigator?.mediaDevices?.getUserMedia;
export const unavailableReason = 'For microphone access, open VNS on localhost on the PC or use HTTPS.';
export async function startAudio() {}
export async function stopAudio() {}
export function attachPlayback(room, setBlocked) {
  const elements = new Map();
  const remove = track => {
    const element = elements.get(track);
    if (element) {
      track.detach(element);
      element.remove();
      elements.delete(track);
    }
  };
  const attach = track => {
    if (track.kind !== Track.Kind.Audio || elements.has(track)) return;
    const element = track.attach();
    elements.set(track, element);
    document.body.appendChild(element);
  };
  const playbackChanged = () => setBlocked(!room.canPlaybackAudio);
  room.on(RoomEvent.TrackSubscribed, attach);
  room.on(RoomEvent.TrackUnsubscribed, remove);
  room.on(RoomEvent.AudioPlaybackStatusChanged, playbackChanged);
  return () => {
    room.off(RoomEvent.TrackSubscribed, attach);
    room.off(RoomEvent.TrackUnsubscribed, remove);
    room.off(RoomEvent.AudioPlaybackStatusChanged, playbackChanged);
    for (const track of elements.keys()) remove(track);
  };
}
