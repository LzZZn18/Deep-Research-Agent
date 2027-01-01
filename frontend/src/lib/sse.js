import { useAuthStore } from '../stores/auth.js';
import { fetchEventSource } from '@microsoft/fetch-event-source';

export function subscribeEvents(taskId, onEvent, onDisconnect, path = '/tasks/' + taskId + '/events') {
  const controller = new AbortController();
  const { signal } = controller;
  fetchEventSource('/api' + path, {
    signal,
    fetch: useAuthStore().authorizedFetch,
    openWhenHidden: true,
    onopen(response) {
      if (!response.ok) throw new Error('HTTP ' + response.status);
    },
    onmessage(ev) {
      if (!signal.aborted && ev.event) onEvent(ev.event, JSON.parse(ev.data || '{}'));
    },
    onerror(error) {
      throw error;
    },
  }).then(disconnected, disconnected);

  function disconnected() {
    if (!signal.aborted) onDisconnect();
  }
  return controller;
}
