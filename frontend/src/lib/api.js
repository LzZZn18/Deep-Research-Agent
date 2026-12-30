import { useAuthStore } from '../stores/auth.js';
import { jsonBody, readResponse } from './http.js';

export async function request(path, init) {
  return readResponse(await useAuthStore().authorizedFetch('/api' + path, init));
}

export function createResearch(question, research_mode = 'auto', options = {}) {
  return request('/research', jsonBody({ question, research_mode, options }));
}
