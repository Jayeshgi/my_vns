import { PermissionsAndroid } from 'react-native';
import Constants, { ExecutionEnvironment } from 'expo-constants';

export const voiceSupported = Constants.executionEnvironment !== ExecutionEnvironment.StoreClient;
/** @type {typeof import('@livekit/react-native') | null} */
const livekit = voiceSupported ? require('@livekit/react-native') : null;
/** @type {typeof import('livekit-client') | null} */
const client = voiceSupported ? require('livekit-client') : null;
livekit?.registerGlobals();

export const unavailableReason = 'Open the VNS Android development APK to make and receive calls.';
export const Room = client?.Room;
export const RoomEvent = client?.RoomEvent;
export async function startAudio() {
  const permission = await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO);
  if (permission === PermissionsAndroid.RESULTS.NEVER_ASK_AGAIN)
    throw new Error('Microphone access is blocked. Allow it in Android Settings. If Microphone is missing, install the updated VNS APK.');
  if (permission !== PermissionsAndroid.RESULTS.GRANTED)
    throw new Error('Microphone permission was declined. End the call and try again, then allow microphone access.');
  await livekit.AudioSession.startAudioSession();
}
export async function stopAudio() {
  await livekit.AudioSession.stopAudioSession();
}
export function attachPlayback(room, setBlocked) { return () => {}; }
