import { computed, onScopeDispose, ref } from 'vue';
import { useTasksStore } from '../stores/tasks.js';
import { request, createResearch } from '../lib/api.js';
import { subscribeEvents } from '../lib/sse.js';
import { applyEvent, isActive, snapshot } from '../lib/progress.js';

export function useTask(id) {
  const store = useTasksStore();
  const path = '/tasks/' + id;
  const task = ref(null);
  const progress = ref(null);
  const error = ref('');
  const action = ref('');
  const elapsed = ref(0);
  const active = computed(() => isActive(task.value?.status));
  let stream, pollTimer, clock, frame;
  let chunks = '';
  let disposed = false;
  let version = 0;

  function stop(keepClock = false) {
    version++;
    stream?.abort();
    stream = null;
    clearTimeout(pollTimer);
    if (frame != null) cancelAnimationFrame(frame);
    frame = null;
    chunks = '';
    if (!keepClock) {
      clearInterval(clock);
      clock = null;
    }
  }

  onScopeDispose(() => {
    disposed = true;
    stop();
  });

  function show(data) {
    const wasActive = active.value;
    task.value = data;
    progress.value = snapshot(data);
    if (!active.value) {
      stop();
      if (wasActive) store.refresh();
    } else if (!clock) {
      const start = Date.now();
      elapsed.value = 0;
      clock = setInterval(() => { elapsed.value = Math.floor((Date.now() - start) / 1000); }, 1000);
    }
  }

  function listen(current) {
    stream = subscribeEvents(id, (event, data) => {
      if (current !== version) return;
      if (event === 'snapshot') return show(data);
      if (event === 'error') error.value = data.message;
      if (event === 'task_end' || event === 'cancelled') {
        // 以持久化结果为准，补齐引用、成本和可恢复的断点。
        reload();
        return;
      }
      if (event === 'plan_start' || event === 'plan') task.value.status = 'running';
      if (event === 'plan' && data.research_config) {
        task.value.resolved_mode = data.resolved_mode;
        task.value.research_config = data.research_config;
      }
      if (event === 'answer_chunk') {
        chunks += data.content || '';
        frame ??= requestAnimationFrame(() => {
          progress.value.report += chunks;
          chunks = '';
          frame = null;
        });
        return;
      }
      if (event === 'answer' || event === 'answer_start') chunks = '';
      applyEvent(progress.value, event, data);
    }, () => {
      if (current === version) reload(true);
    });
  }

  async function reload(poll = false) {
    if (disposed) return;
    stop(poll);
    const current = version;
    try {
      const data = await request(path);
      if (current !== version) return;
      show(data);
      if (!active.value) return;
      if (!poll) return listen(current);
    } catch (e) {
      if (current !== version) return;
      error.value = '加载研究任务失败，' + e.message;
      if (!active.value) return;
    }
    pollTimer = setTimeout(() => reload(true), 1500);
  }

  async function perform(kind) {
    if (action.value || !task.value) return;
    action.value = kind;
    error.value = '';
    try {
      if (kind === 'restart') {
        const result = await createResearch(task.value.question,
          task.value.research_config ? task.value.research_mode : 'auto', task.value.research_config?.options);
        return disposed ? null : result.task_id;
      }
      const endpoint = kind === 'cancel' ? '/cancel?run_id=' + task.value.run_id : '/resume';
      const result = await request(path + endpoint, { method: 'POST' });
      if (disposed) return;
      if (kind === 'cancel' && task.value.run_id === result.run_id) {
        show({ ...task.value, status: result.status });
      }
      await reload();
    } catch (e) {
      error.value = e.message;
      await reload();
    } finally {
      action.value = '';
      if (kind !== 'cancel' || disposed) store.refresh();
    }
  }

  reload();
  return { task, progress, active, elapsed, action, error, perform, reload };
}
