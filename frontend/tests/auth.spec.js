// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { createApp, nextTick } from 'vue';
import { createPinia, setActivePinia } from 'pinia';
import App from '../src/App.vue';
import router, { destination } from '../src/router/index.js';
import { useAuthStore } from '../src/stores/auth.js';
import { useTasksStore } from '../src/stores/tasks.js';

const user = { id: 9, username: '小明', email: 'test@example.org', created_at: '2026-01-01' };
const authResult = (token = 'first') => Response.json({ user, access_token: token });
const expired = () => Response.json({ detail: '请重新登录' }, { status: 401 });
let app, pinia;

beforeEach(() => {
  pinia = createPinia();
  setActivePinia(pinia);
  vi.stubGlobal('scrollTo', vi.fn());
  vi.stubGlobal('fetch', vi.fn());
});

afterEach(() => {
  app?.unmount();
  app = null;
  document.body.innerHTML = '';
  vi.unstubAllGlobals();
});

function fill(form, values) {
  const fields = form.querySelectorAll('input');
  expect(fields).toHaveLength(values.length);
  fields.forEach((field, i) => {
    field.value = values[i];
    field.dispatchEvent(new Event('input', { bubbles: true }));
  });
  form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
}

it('未登录访问个人页 → 注册校验 → 返回个人页 → 修改资料 → 退出 → 登录', async () => {
  fetch.mockImplementation(async (url, init) => {
    switch (url) {
      case '/api/auth/refresh': return expired();
      case '/api/auth/login':
      case '/api/auth/register': return authResult();
      case '/api/auth/profile': return Response.json({ ...user, ...JSON.parse(init.body) });
      case '/api/auth/logout': return Response.json({ ok: true });
      case '/api/tasks': return Response.json([{ id: 1, question: '我的历史', status: 'done' }]);
      case '/api/queue/stats': return Response.json({ tasks: {} });
      default: throw new Error(url);
    }
  });
  router.options.history.replace('/profile');
  document.body.innerHTML = '<div id="app"></div>';
  app = createApp(App).use(pinia).use(router);
  app.mount('#app');
  await router.isReady();
  await nextTick();
  expect(location.pathname).toBe('/login');
  expect(router.currentRoute.value.query.redirect).toBe('/profile');
  expect(document.querySelector('.sidebar')).toBeNull();
  document.querySelector('.account-switch a').click();
  await vi.waitFor(() => expect(location.pathname).toBe('/register'));
  const form = document.querySelector('form');
  fill(form, [user.username, user.email, 'example-password', 'mismatch']);
  await vi.waitFor(() => expect(form.textContent).toContain('密码不一致'));
  expect(fetch).toHaveBeenCalledTimes(1);
  fill(form, [user.username, user.email, 'example-password', 'example-password']);
  await vi.waitFor(() => expect(document.querySelector('.profile')).toBeTruthy());
  expect(location.pathname).toBe('/profile');
  expect(document.body.textContent).toContain('我的历史');
  fill(document.querySelector('.profile form'), ['小林', user.email]);
  await vi.waitFor(() => expect(document.querySelector('.user-meta').textContent).toContain('小林'));
  document.querySelector('.user-trigger').click();
  await nextTick();
  document.querySelector('.user-menu nav button').click();
  await vi.waitFor(() => expect(location.pathname).toBe('/login'));
  expect(useTasksStore().tasks).toEqual([]);
  expect(document.querySelector('.sidebar')).toBeNull();
  fill(document.querySelector('form'), [user.email, 'example-password']);
  await vi.waitFor(() => expect(document.querySelector('.input-card')).toBeTruthy());
  expect(destination('//external.example.org')).toBe('/');
});

it('刷新页面恢复登录，并发请求遇到过期令牌只轮换一次', async () => {
  let refreshes = 0;
  fetch.mockImplementation(async (url, init) => {
    if (url === '/api/auth/refresh') {
      expect(init.headers['X-Requested-With']).toBe('DeepResearch');
      return authResult(++refreshes === 1 ? 'first' : 'second');
    }
    return init.headers.get('Authorization') === 'Bearer second' ? Response.json({}) : expired();
  });
  const auth = useAuthStore();
  await auth.restore();
  expect(auth.user.id).toBe(user.id);
  const results = await Promise.all(['/tasks', '/queue/stats'].map(path => auth.authorizedFetch('/api' + path)));
  expect(results.every(result => result.ok)).toBe(true);
  expect(refreshes).toBe(2);
  expect(fetch).toHaveBeenCalledTimes(6);
});

it('会话失效后清除身份，拒绝将旧请求重放给另一账号', async () => {
  const auth = useAuthStore();
  fetch.mockResolvedValueOnce(authResult()).mockResolvedValueOnce(expired())
    .mockResolvedValueOnce(Response.json({ user: { id: 42 }, access_token: 'other' }));
  await auth.restore();
  await expect(auth.authorizedFetch('/api/research', { method: 'POST' })).rejects.toThrow('账号已切换');
  expect(auth.user).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(3);
});
