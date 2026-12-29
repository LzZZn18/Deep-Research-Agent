// @vitest-environment jsdom
import { afterEach, it, expect, vi } from 'vitest';
import { createApp, nextTick } from 'vue';
import Dashboard from '../src/views/Dashboard.vue';
import { request } from '../src/lib/api.js';

vi.mock('../src/lib/api.js', () => ({ request: vi.fn() }));
let app;
afterEach(() => {
  app?.unmount();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.innerHTML = '';
});

it('渲染 SVG 图表、切换指标、打开状态明细，忽略过期请求', async () => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
    measureText: s => ({ width: String(s).length * 8 }),
  });
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(440);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(256);
  const row = { day: '2026-01-01', prompt_tokens: 100, completion_tokens: 80, tokens: 180,
    cost: 0.5, avg_ms: 2300, max_ms: 3500, success: 0.8 };
  const overview = { trends: [row], summary: row, modes: { simple: 1200, research: null },
    agents: [{ agent: 'researcher', tokens: 180, cost: 0.5, ms: 600 }],
    status: { done: 0.4, failed: 0.1, cancelled: 0.5 }, estimated: true };
  let finish;
  request.mockImplementation(async url => {
    if (url.includes('ranking')) return { items: [{ value: 180, day: row.day, task_id: null }] };
    if (url.includes('7d')) return new Promise(resolve => { finish = resolve; });
    if (url.includes('30d')) return { trends: [] };
    return overview;
  });
  app = createApp(Dashboard);
  app.component('RouterLink', { template: '<a><slot/></a>' });
  app.mount(document.body);
  await vi.waitFor(() => expect(document.querySelectorAll('.plot svg').length).toBe(3));
  expect(document.body.textContent).toContain('80.00%');
  expect(document.body.textContent).toContain('已删除任务');
  document.querySelector('.plots .switches button:last-child').click();
  await nextTick();
  expect(document.querySelector('.plot').textContent).toContain('预估费用');
  document.querySelector('.statuses button:nth-child(2)').click();
  await nextTick();
  expect(request.mock.calls.at(-1)[0]).toContain('status=failed');
  const buttons = document.querySelectorAll('header .filters .switches button');
  buttons[1].click();
  await nextTick();
  buttons[2].click();
  await nextTick();
  finish(overview);
  await new Promise(resolve => setTimeout(resolve, 5));
  expect(document.body.textContent).toContain('暂无数据');
  expect(document.querySelector('.plot')).toBeNull();
});
