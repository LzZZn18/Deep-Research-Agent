import { useAuthStore } from '../stores/auth.js';
import { jsonBody, readResponse } from './http.js';

export async function request(path, init) {
  return readResponse(await useAuthStore().authorizedFetch('/api' + path, init));
}

export function createResearch(question) {
  return request('/research', jsonBody({ question }));
}
