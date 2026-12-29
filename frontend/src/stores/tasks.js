import { defineStore } from 'pinia';
import { ref } from 'vue';
import { request } from '../lib/api.js';

export const useTasksStore = defineStore('tasks', () => {
  const tasks = ref([]);
  const queueStats = ref(null);
  let version = 0;

  async function refresh() {
    const current = ++version;
    const [history, stats] = await Promise.allSettled([
      request('/tasks'), request('/queue/stats'),
    ]);
    if (current !== version) return;
    if (history.status === 'fulfilled') tasks.value = history.value;
    if (stats.status === 'fulfilled') queueStats.value = stats.value;
  }

  function clear() {
    version++;
    tasks.value = [];
    queueStats.value = null;
  }

  return { tasks, queueStats, refresh, clear };
});
