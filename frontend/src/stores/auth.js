import { defineStore } from 'pinia';
import { ref } from 'vue';
import { jsonBody, readResponse } from '../lib/http.js';

// 同一浏览器多个标签共享刷新 Cookie，轮换时串行提交。
function withCookieLock(fn) {
  return globalThis.navigator?.locks?.request
    ? navigator.locks.request('deepresearch-session', fn)
    : fn();
}

export const useAuthStore = defineStore('auth', () => {
  const user = ref(null);
  const ready = ref(false);
  const restoreError = ref('');
  let token = '';
  let refreshing;
  let generation = 0;

  function clear() {
    generation++;
    token = '';
    user.value = null;
    ready.value = true;
    restoreError.value = '';
  }

  function session(path, body = {}) {
    const current = generation;
    return withCookieLock(async () => {
      if (current !== generation) return;
      const result = await readResponse(await fetch('/api/auth/' + path, jsonBody(body)));
      if (current !== generation) return;
      if (path === 'refresh' && user.value && user.value.id !== result.user.id) {
        clear();
        throw new Error('登录账号已切换，请重新登录');
      }
      token = result.access_token;
      user.value = result.user;
      ready.value = true;
      restoreError.value = '';
    });
  }

  function refresh() {
    if (!refreshing) {
      const current = generation;
      refreshing = session('refresh').catch(e => {
        if (current === generation && e.status === 401) clear();
        throw e;
      }).finally(() => { refreshing = null; });
    }
    return refreshing;
  }

  async function restore() {
    if (ready.value) return;
    try {
      await refresh();
    } catch (e) {
      if (e.status !== 401) restoreError.value = '暂时无法恢复登录，请检查网络或重试。';
    }
  }

  async function logout() {
    await withCookieLock(async () => {
      await readResponse(await fetch('/api/auth/logout', jsonBody({})));
      clear();
    });
  }

  async function authorizedFetch(url, init = {}) {
    const current = generation;
    const originalToken = token;
    const send = () => {
      const headers = new Headers(init.headers);
      if (token) headers.set('Authorization', 'Bearer ' + token);
      return fetch(url, { ...init, headers });
    };
    let response = await send();
    if (response.status === 401 && current === generation && originalToken) {
      if (token === originalToken) await refresh();
      if (current === generation && token) response = await send();
    }
    if (current !== generation) throw new Error('登录状态已改变');
    return response;
  }

  return { user, ready, restoreError, restore, session, logout, clear, authorizedFetch };
});
