<script setup>
import { ref, watch } from 'vue';
import { request } from '../lib/api.js';
import { taskStatusText } from '../lib/format.js';
import { duration, tokens, money } from '../lib/dashboard.js';

const props = defineProps({ query: String, status: String });
defineEmits(['back']);
const metric = ref('tokens'), page = ref(1), retry = ref(0);
const result = ref(null), failed = ref(false);
const format = { tokens, cost: money, duration };
watch(() => props.status, () => { page.value = 1; });
watch([() => props.status, metric, page, retry, () => props.query], async (_, __, cleanup) => {
  const controller = new AbortController();
  cleanup(() => controller.abort());
  failed.value = false;
  result.value = null;
  const filter = props.status ? '&status=' + props.status + '&page=' + page.value : '&metric=' + metric.value;
  try {
    const data = await request('/dashboard/ranking?' + props.query + filter, { signal: controller.signal });
    if (!controller.signal.aborted) result.value = data;
  } catch {
    if (!controller.signal.aborted) failed.value = true;
  }
}, { immediate: true });
</script>

<template>
  <article aria-live="polite">
    <header>
      <h2>{{ status ? taskStatusText(status) + '任务明细' : '资源消耗 TOP 5' }}</h2>
      <button v-if="status" class="outline" @click="$emit('back')">返回排行</button>
      <select v-else v-model="metric" aria-label="排行指标">
        <option value="tokens">Token</option><option value="cost">费用</option><option value="duration">完成耗时</option>
      </select>
    </header>
    <p v-if="failed">加载失败 <button class="outline" @click="retry++">重试</button></p>
    <p v-else-if="!result">加载中…</p>
    <template v-else>
      <p v-if="!result.items.length">暂无对应记录</p>
      <div v-for="(row, i) in result.items" :key="i" class="rank-entry">
        <b v-if="!status">{{ i + 1 }}</b>
        <RouterLink v-if="row.task_id" :to="'/tasks/' + row.task_id" :title="row.question">{{ row.question }}</RouterLink>
        <small v-else>已删除任务</small>
        <span>{{ status ? row.day : (row.estimated ? '约 ' : '') + format[metric](row.value) }}</span>
      </div>
      <div v-if="status && (result.has_more || page > 1)" class="filters">
        <button class="outline" :disabled="page === 1" @click="page--">上一页</button>
        {{ page }}
        <button class="outline" :disabled="!result.has_more" @click="page++">下一页</button>
      </div>
    </template>
  </article>
</template>
