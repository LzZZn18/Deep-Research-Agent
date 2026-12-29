import test from 'node:test';
import assert from 'node:assert/strict';
import { setImmediate } from 'node:timers/promises';
import { effectScope } from 'vue';
import { createPinia, setActivePinia } from 'pinia';
import { useTask } from '../src/composables/useTask.js';
import { snapshot, applyEvent } from '../src/lib/progress.js';

function setup(t, post) {
  setActivePinia(createPinia());
  const scope = effectScope();
  const data = { id: 7, run_id: 0, status: 'running', question: 'q', stage: 'planned' };
  let stream;
  const api = async (url, options) => {
    if (url === '/api/tasks/7/events') {
      return new Response(new ReadableStream({ start(c) { stream = c; } }));
    }
    if (options?.method === 'POST') return post(url, data);
    if (url === '/api/tasks/7') return Response.json(data);
    return Response.json([]);
  };
  const original = global.fetch;
  global.fetch = api;
  global.window = { fetch: api, clearTimeout };
  global.document = { removeEventListener() {} };
  t.after(() => {
    scope.stop();
    global.fetch = original;
    delete global.window;
    delete global.document;
  });
  const state = scope.run(() => useTask('7'));
  return { state, data, disconnect: () => stream.close() };
}

test('取消等待服务端确认，禁止重复提交，续跑切换到新轮次', async t => {
  let resolve;
  const calls = [];
  const { state } = setup(t, (url, data) => {
    calls.push(url);
    if (url.endsWith('/resume')) {
      data.status = 'pending';
      data.run_id++;
      return Response.json(data);
    }
    return new Promise(done => {
      resolve = () => {
        data.status = 'cancelled';
        done(Response.json(data));
      };
    });
  });
  await setImmediate();
  const pending = state.perform('cancel');
  await state.perform('cancel');
  assert.equal(state.active.value, true);
  assert.equal(state.action.value, 'cancel');
  assert.deepEqual(calls, ['/api/tasks/7/cancel?run_id=0']);
  resolve();
  await pending;
  assert.equal(state.active.value, false);
  assert.equal(state.task.value.status, 'cancelled');
  await state.perform('resume');
  assert.equal(state.active.value, true);
  assert.equal(state.task.value.run_id, 1);
});

test('取消冲突刷新已完成的报告，不显示已取消', async t => {
  const { state } = setup(t, (_, data) => {
    Object.assign(data, { status: 'done', report: 'final' });
    return Response.json({ detail: '已完成' }, { status: 409 });
  });
  await setImmediate();
  await state.perform('cancel');
  assert.equal(state.error.value, '已完成');
  assert.equal(state.task.value.status, 'done');
  assert.equal(state.progress.value.report, 'final');
});

test('SSE 断开后通过轮询识别其他页面取消的任务', async t => {
  const { state, data, disconnect } = setup(t);
  await setImmediate();
  data.status = 'cancelled';
  disconnect();
  await setImmediate();
  assert.equal(state.active.value, false);
  assert.equal(state.task.value.status, 'cancelled');
});

test('历史和实时共用进度，取消后清空未完成报告', () => {
  const plan = { sub_questions: ['q'] };
  const progress = snapshot({ status: 'running', plan, stage: 'planned' });
  applyEvent(progress, 'researcher_done', { index: 0 });
  assert.equal(progress.step, 2);
  const stopped = snapshot({ status: 'cancelled', plan, stage: 'planned', report: 'partial' });
  assert.equal(stopped.report, '');
  assert.equal(stopped.researchers[0].status, 'stopped');
});
