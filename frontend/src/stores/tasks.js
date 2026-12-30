import { defineStore } from 'pinia';
import { ref } from 'vue';
import { request } from '../lib/api.js';
import { jsonBody } from '../lib/http.js';

export const useTasksStore = defineStore('tasks', () => {
  const tasks = ref([]);
  const queueStats = ref(null);
  const mode = ref('');
  const query = ref('');
  const favoritesOnly = ref(false);
  const page = ref(1);
  const pages = ref(1);
  const total = ref(0);
  const loading = ref(false);
  const error = ref('');
  let version = 0;
  let statsVersion = 0;

  async function loadHistory() {
    const current = ++version;
    const params = new URLSearchParams({ page: page.value, page_size: 10 });
    if (mode.value) params.set('mode', mode.value);
    if (query.value) params.set('q', query.value);
    if (favoritesOnly.value) params.set('favorites_only', 'true');
    loading.value = true;
    try {
      const result = await request('/tasks?' + params);
      if (current !== version) return;
      if (!Array.isArray(result.items)) throw new Error('请重启后端以加载新版历史记录');
      tasks.value = result.items;
      total.value = result.total;
      pages.value = result.pages;
      page.value = result.page;
      error.value = '';
    } catch (e) {
      if (current === version) error.value = e.message;
    } finally {
      if (current === version) loading.value = false;
    }
  }

  async function loadQueue() {
    const current = ++statsVersion;
    try {
      const result = await request('/queue/stats');
      if (current === statsVersion) queueStats.value = result;
    } catch {
      // 队列统计暂不可用时，仍可单独加载历史记录。
    }
  }

  function refresh() {
    return Promise.all([loadHistory(), loadQueue()]);
  }

  function browse(nextPage, text = query.value, favorites = favoritesOnly.value) {
    page.value = nextPage;
    query.value = text.trim();
    favoritesOnly.value = favorites;
    tasks.value = [];
    error.value = '';
    return loadHistory();
  }

  async function setFavorite(id, value) {
    await request('/tasks/' + id + '/favorite', jsonBody({ is_favorite: value }, 'PUT'));
    await loadHistory();
  }

  async function remove(id) {
    await request('/tasks/' + id, { method: 'DELETE' });
    await loadHistory();
  }

  function clear() {
    version++;
    statsVersion++;
    tasks.value = [];
    queueStats.value = null;
    mode.value = query.value = error.value = '';
    total.value = 0;
    page.value = pages.value = 1;
    favoritesOnly.value = loading.value = false;
  }

  return { tasks, queueStats, mode, query, favoritesOnly, page, pages, total, loading, error,
    refresh, clear, loadHistory, browse, setFavorite, remove };
});
