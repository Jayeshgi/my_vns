export const voiceSupported = false;
export const unavailableReason = 'This app cannot make or receive voice calls. For this test, open VNS on your PC or use the VNS Android development APK.';
/** @type {typeof import('livekit-client').Room | null} */
export const Room = null;
/** @type {typeof import('livekit-client').RoomEvent | null} */
export const RoomEvent = null;
export async function startAudio() {}
export async function stopAudio() {}
export function attachPlayback(room, setBlocked) { return () => {}; }
