// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { createApp, nextTick } from 'vue';
import { createPinia, setActivePinia } from 'pinia';
import { createMemoryHistory, createRouter } from 'vue-router';
import TaskHistory from '../src/components/TaskHistory.vue';
import { useTasksStore } from '../src/stores/tasks.js';

let app;
afterEach(() => {
  app?.unmount();
  document.body.innerHTML = '';
  vi.unstubAllGlobals();
});

function result(items, page = 1, pages = 1) {
  return Response.json({ items, page, pages, total: (pages - 1) * 10 + items.length });
}

it('翻页、搜索、收藏和删除当前记录', async () => {
  const pinia = createPinia();
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: {} }, { name: 'task', path: '/tasks/:id', component: {} }],
  });
  await router.push('/tasks/2');
  const task = { id: 2, question: '向量数据库', status: 'done', is_favorite: false };
  let deleted = false;
  const calls = [];
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    calls.push(url);
    if (options.method === 'DELETE') {
      deleted = true;
      return Response.json({ deleted });
    }
    if (options.method === 'PUT') {
      task.is_favorite = JSON.parse(options.body).is_favorite;
      return Response.json({ is_favorite: task.is_favorite });
    }
    const params = new URL(url, 'http://localhost').searchParams;
    if (params.get('q')) return result(deleted ? [] : [task]);
    const page = Number(params.get('page'));
    return result(page === 1 ? [{ ...task, id: 1, status: 'running' }] : [task], page, 2);
  }));
  app = createApp(TaskHistory).use(pinia).use(router);
  app.mount(document.body.appendChild(document.createElement('div')));
  const store = useTasksStore();
  await store.loadHistory();
  const get = selector => document.querySelector(selector);
  expect(get('.danger').disabled).toBe(true);
  get('.history-pagination button:last-child').click();
  await vi.waitFor(() => expect(get('a')?.getAttribute('href')).toBe('/tasks/2'));
  const search = get('input');
  search.value = '向量';
  search.dispatchEvent(new Event('input'));
  await vi.waitFor(() => expect(store.query).toBe('向量'));
  expect(store.page).toBe(1);
  get('.history-actions button').click();
  await vi.waitFor(() => expect(get('.history-actions button')?.getAttribute('aria-pressed')).toBe('true'));
  get('.history-filters button:nth-child(2)').click();
  await nextTick();
  await vi.waitFor(() => expect(get('.history-actions .danger')).toBeTruthy());
  expect(calls.at(-1)).toContain('favorites_only=true');
  get('.history-actions .danger').click();
  await nextTick();
  expect(deleted).toBe(false);
  get('.history-confirm button').click();
  await nextTick();
  expect(deleted).toBe(false);
  get('.history-actions .danger').click();
  await nextTick();
  get('.history-confirm .danger').click();
  await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/'));
  expect(store.tasks).toEqual([]);
  expect(get('.history-empty').textContent).toContain('没有匹配');
});

it('旧请求不会覆盖新的搜索结果', async () => {
  setActivePinia(createPinia());
  const store = useTasksStore();
  let finish;
  vi.stubGlobal('fetch', vi.fn()
    .mockReturnValueOnce(new Promise(resolve => { finish = resolve; }))
    .mockResolvedValueOnce(result([{ id: 2 }])));
  const older = store.browse(1, 'a');
  await store.browse(1, 'ab');
  finish(result([{ id: 1 }]));
  await older;
  expect(store.tasks).toEqual([{ id: 2 }]);
});
