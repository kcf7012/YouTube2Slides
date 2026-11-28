// Keep in sync with backend/paths.py VIDEO_ID_PATTERN.
export const isBackendVideoId = (id) =>
  typeof id === 'string' && /^[A-Za-z0-9_-]{11}$/.test(id);
