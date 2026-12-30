// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { createApp, nextTick } from 'vue';
import { createPinia } from 'pinia';
import { createMemoryHistory, createRouter } from 'vue-router';
import NewResearch from '../src/views/NewResearch.vue';
import { useAuthStore } from '../src/stores/auth.js';
import { defaults, sameSettings } from '../src/lib/strategy.js';

let app;
afterEach(() => {
  app?.unmount();
  document.body.innerHTML = '';
  vi.restoreAllMocks();
});

it('更换模式保留语言，重置上限，允许零轮审核，提交完整配置', async () => {
  const pinia = createPinia();
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: NewResearch }, { path: '/tasks/:id', name: 'task', component: {} }],
  });
  await router.push('/');
  let payload;
  const auth = useAuthStore(pinia);
  vi.spyOn(auth, 'authorizedFetch').mockImplementation(async (url, init) => {
    if (url.includes('lookup')) return Response.json({ task: { research_mode: 'auto', options: defaults() } });
    if (url === '/api/research') {
      payload = JSON.parse(init.body);
      return Response.json({ task_id: 12 });
    }
    return Response.json({ items: [], total: 0, page: 1, pages: 1 });
  });
  app = createApp(NewResearch).use(pinia).use(router);
  app.mount(document.body);
  const el = s => document.querySelector(s);
  const set = async (element, value, type = 'change') => {
    element.value = value;
    element.dispatchEvent(new Event(type));
    await nextTick();
  };
  expect(el('.choose').textContent).toContain('自动模式');
  el('.advanced-toggle').click();
  await nextTick();
  const selects = document.querySelectorAll('select');
  await set(selects[0], 'en');
  await set(selects[3], '2');
  el('.choose').click();
  await nextTick();
  el('.mode-menu button:last-child').click();
  await nextTick();
  expect(selects[0].value).toBe('en');
  expect(selects[3].selectedIndex).toBe(0);
  expect(selects[3].options[0].textContent).toContain('8');
  el('.reset').click();
  await nextTick();
  expect(selects[0].value).toBe('auto');
  await set(selects[4], '0');
  await set(el('textarea'), 'test', 'input');
  el('.btn-primary').click();
  await vi.waitFor(() => expect(payload).toEqual({ question: 'test', research_mode: 'deep',
    options: { ...defaults(), max_critic_rounds: 0 } }));
  expect(sameSettings(payload, 'deep', payload.options)).toBe(true);
  expect(sameSettings(payload, 'deep', defaults())).toBe(false);
  expect(sameSettings(payload, 'quick', payload.options)).toBe(false);
});
