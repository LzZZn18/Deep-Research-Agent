<script setup>
import { onUnmounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useTasksStore } from '../stores/tasks.js';
import { fmtDate, taskStatusText } from '../lib/format.js';
import { labels, modes, modeName } from '../lib/strategy.js';
import { isActive } from '../lib/progress.js';

const store = useTasksStore();
const route = useRoute();
const router = useRouter();
const text = ref(store.query);
const busy = ref(null);
const actionError = ref('');
const confirming = ref(null);
const list = ref(null);
let timer;
onUnmounted(() => clearTimeout(timer));

function browse(page = 1, favorites = store.favoritesOnly) {
  clearTimeout(timer);
  confirming.value = null;
  actionError.value = '';
  if (list.value) list.value.scrollTop = 0;
  store.browse(page, text.value, favorites);
}

function search() {
  clearTimeout(timer);
  timer = setTimeout(browse, 300);
}

async function change(task, remove = false) {
  if (busy.value !== null) return;
  busy.value = task.id;
  actionError.value = '';
  try {
    if (remove) {
      await store.remove(task.id);
      if (route.name === 'task' && Number(route.params.id) === task.id) await router.replace('/');
    } else {
      await store.setFavorite(task.id, !task.is_favorite);
    }
  } catch (e) {
    actionError.value = e.message;
    if (e.status === 404 || e.status === 409) store.loadHistory();
  } finally {
    busy.value = confirming.value = null;
  }
}
</script>

<template>
  <div class="history-search">
    <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>
    <input v-model="text" type="search" maxlength="200" aria-label="搜索问题或报告"
           placeholder="搜索问题或报告" @input="search" @keydown.enter.prevent="browse()" />
  </div>
  <div class="history-filters" aria-label="历史记录筛选">
    <button :aria-pressed="!store.favoritesOnly" @click="browse(1, false)">全部</button>
    <button :aria-pressed="store.favoritesOnly" @click="browse(1, true)">已收藏</button>
    <select v-model="store.mode" aria-label="按选择的研究模式筛选" @change="browse()">
      <option value="">所有模式</option>
      <option v-for="key in [...Object.keys(modes), 'legacy']" :key="key" :value="key">{{ labels[key] }}</option>
    </select>
    <span aria-live="polite">共 {{ store.total }} 条</span>
  </div>
  <div v-if="actionError || store.error" class="history-error" role="alert">
    {{ actionError || store.error }}
    <button v-if="store.error" @click="store.loadHistory()">重试</button>
  </div>
  <div ref="list" class="history-list" :aria-busy="store.loading">
    <div v-if="!store.tasks.length && !store.error" class="history-empty">
      {{ store.loading ? '正在加载…' : store.query ? '没有匹配的研究' : store.favoritesOnly ? '还没有收藏的研究' : '暂无历史记录' }}
    </div>
    <div v-for="task in store.tasks" :key="task.id" class="history-item"
         :class="{ active: route.name === 'task' && Number(route.params.id) === task.id }"
         @keydown.esc="confirming = null">
      <RouterLink :to="{ name: 'task', params: { id: task.id } }" :title="task.question">
        <div class="history-q">{{ task.question }}</div>
        <small>{{ modeName(task) }}</small>
        <div class="history-meta">
          <span class="dot" :class="task.status"></span>
          {{ fmtDate(task.created_at) }} · {{ taskStatusText(task.status) }}
        </div>
      </RouterLink>
      <div v-if="confirming === task.id" class="history-confirm">
        <span>删除这条记录？</span>
        <button :disabled="busy !== null" @click="confirming = null">取消</button>
        <button class="danger" :disabled="busy !== null" @click="change(task, true)">确认删除</button>
      </div>
      <div v-else class="history-actions">
        <button :aria-pressed="task.is_favorite" :disabled="busy !== null"
                :title="task.is_favorite ? '取消收藏' : '收藏'"
                :aria-label="(task.is_favorite ? '取消收藏 ' : '收藏 ') + task.question"
                @click="change(task)">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="m12 2 3.1 6.3 7 .99-5.05 4.93 1.19 6.96L12 17.9l-6.24 3.28 1.19-6.96L1.9 9.29l7-.99Z"/>
          </svg>
        </button>
        <button class="danger" :disabled="busy !== null || isActive(task.status)"
                :title="isActive(task.status) ? '请先取消研究' : '删除记录'"
                :aria-label="'删除 ' + task.question" @click="confirming = task.id">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>
          </svg>
        </button>
      </div>
    </div>
  </div>
  <nav v-if="store.pages > 1" class="history-pagination" aria-label="历史记录分页">
    <button :disabled="store.page <= 1" @click="browse(store.page - 1)">上一页</button>
    <span>{{ store.page }} / {{ store.pages }}</span>
    <button :disabled="store.page >= store.pages" @click="browse(store.page + 1)">下一页</button>
  </nav>
</template>

<style scoped>
button {
  border: none;
  background: transparent;
  color: var(--text-dim);
  padding: 5px 8px;
  font: inherit;
  font-size: 12px;
  border-radius: 6px;
  cursor: pointer;
}
button:hover:not(:disabled), .history-filters button[aria-pressed="true"] {
  background: var(--blue-soft);
  color: var(--blue-dark);
}
button:disabled { cursor: default; opacity: .42; }
svg { width: 16px; height: 16px; stroke: currentColor; stroke-width: 1.7; fill: none; stroke-linejoin: round; stroke-linecap: round; }
.history-search, .history-filters, .history-actions, .history-confirm, .history-pagination {
  display: flex;
  align-items: center;
  gap: 3px;
  font-size: 12px;
  color: var(--text-dim);
}
.history-search { gap: 7px; border: 1px solid var(--border); border-radius: 9px; padding: 0 10px; }
.history-search:focus-within { border-color: var(--blue); box-shadow: 0 0 0 2px var(--blue-soft); }
input { flex: 1; min-width: 0; border: none; outline: none; background: none; font: inherit; font-size: 13px; padding: 9px 0; }
.history-filters select { max-width: 76px; border: 0; color: #475878; background: transparent; font: inherit; cursor: pointer; }
.history-item small { font-size: 11px; color: var(--blue-dark); }
.history-filters { flex-wrap: wrap; margin: 9px 0 6px; }
.history-filters span { margin-left: auto; padding-right: 5px; }
.history-item { position: relative; padding: 0; cursor: auto; }
.history-item a { display: block; padding: 10px; text-decoration: none; }
.history-q { overflow-wrap: anywhere; }
.history-meta { min-height: 20px; }
.history-actions { position: absolute; right: 5px; bottom: 6px; gap: 0; }
.history-actions button { display: grid; place-items: center; padding: 6px; }
.history-actions button[aria-pressed="true"] { color: #cf8500; }
.history-actions button[aria-pressed="true"] svg { fill: #ffc845; }
.history-confirm { padding: 0 8px 8px; }
.history-confirm span { margin-right: auto; }
.history-confirm .danger, .danger:hover:not(:disabled) { color: #b42318; background: #ffebe9; }
.history-pagination { justify-content: space-between; padding-top: 8px; border-top: 1px solid var(--border); }
.history-error { font-size: 12px; color: var(--red); padding: 6px; }
</style>
