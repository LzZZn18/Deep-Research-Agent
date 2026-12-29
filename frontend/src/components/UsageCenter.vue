<script setup>
import { onUnmounted, ref } from 'vue';
import { request } from '../lib/api.js';
import { agentLabel, accountTime } from '../lib/format.js';

const periods = { all: '累计', month: '本月', today: '今日' };
const selected = ref('all');
const data = ref(null);
const loading = ref(false);
const error = ref('');
const tokens = new Intl.NumberFormat('zh-CN');
const currency = new Intl.NumberFormat('zh-CN', {
  style: 'currency', currency: 'CNY', minimumFractionDigits: 2, maximumFractionDigits: 6,
});
let controller;
let requestedPage = 1;

async function load(period, page = 1) {
  controller?.abort();
  controller = new AbortController();
  const { signal } = controller;
  if (period !== selected.value) data.value = null;
  selected.value = period;
  requestedPage = page;
  error.value = '';
  loading.value = true;
  try {
    const result = await request(`/users/usage?period=${period}&page=${page}`, { signal });
    if (!signal.aborted) data.value = result;
  } catch (e) {
    if (!signal.aborted) error.value = e.message;
  } finally {
    if (!signal.aborted) loading.value = false;
  }
}

onUnmounted(() => controller?.abort());
load('all');
</script>

<template>
  <section class="usage" :aria-busy="loading">
    <div class="usage-toolbar">
      <div class="periods" role="group" aria-label="统计时段">
        <button v-for="(label, key) in periods" :key="key" :aria-pressed="selected === key"
                @click="load(key)">{{ label }}</button>
      </div>
      <button class="refresh" :disabled="loading" @click="load(selected, data?.page)">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 10a8 8 0 1 0-1 7M20 4v6h-6"/></svg>
        {{ loading ? '加载中…' : '刷新' }}
      </button>
    </div>
    <div v-if="error" role="alert" class="account-error">
      {{ error }} <button class="retry-btn" @click="load(selected, requestedPage)">重试</button>
    </div>
    <template v-if="data">
      <div class="card summary" aria-live="polite">
        <div>
          <span>{{ periods[selected] }} Token 消耗</span>
          <strong>{{ tokens.format(data.summary.total_tokens) }}</strong>
          <div class="split">
            <span>输入 {{ tokens.format(data.summary.prompt_tokens) }}</span>
            <span>输出 {{ tokens.format(data.summary.completion_tokens) }}</span>
          </div>
        </div>
        <div>
          <span>{{ periods[selected] }}预估费用</span>
          <strong>{{ currency.format(data.summary.cost) }}</strong>
          <span>按调用时记录的模型价格估算</span>
        </div>
      </div>

      <details v-if="data.agents.length" class="card agents">
        <summary>各 Agent 用量</summary>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Agent</th><th>输入</th><th>输出</th><th>总 Token</th><th>预估费用</th></tr></thead>
            <tbody>
              <tr v-for="agent in data.agents" :key="agent.agent">
                <td>{{ agentLabel(agent.agent) }}</td>
                <td>{{ tokens.format(agent.prompt_tokens) }}</td>
                <td>{{ tokens.format(agent.completion_tokens) }}</td>
                <td>{{ tokens.format(agent.total_tokens) }}</td>
                <td>{{ currency.format(agent.cost) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>

      <section class="card usage-list">
        <h2 class="card-title">消费明细</h2>
        <p class="account-sub">按研究汇总所选时段内的模型调用，时间为北京时间。</p>
        <div v-if="data.items.length" class="table-wrap">
          <table>
            <thead>
              <tr><th>研究问题</th><th>Token</th><th>预估费用</th><th>最近调用</th></tr>
            </thead>
            <tbody>
              <tr v-for="(item, i) in data.items" :key="item.task_id ?? 'deleted-' + i">
                <td>
                  <RouterLink v-if="item.task_id" :to="{ name: 'task', params: { id: item.task_id } }"
                              :title="item.question">{{ item.question }}</RouterLink>
                  <span v-else class="muted">已删除的研究</span>
                </td>
                <td>{{ tokens.format(item.total_tokens) }}</td>
                <td>{{ currency.format(item.cost) }}</td>
                <td>{{ accountTime(item.last_used_at) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="empty">所选时段暂无消费明细</p>
        <nav v-if="data.page > 1 || data.has_more" aria-label="消费明细分页">
          <button class="btn-ghost" :disabled="loading || data.page <= 1" @click="load(selected, data.page - 1)">上一页</button>
          <span>第 {{ data.page }} 页</span>
          <button class="btn-ghost" :disabled="loading || !data.has_more" @click="load(selected, data.page + 1)">下一页</button>
        </nav>
      </section>
    </template>
  </section>
</template>

<style scoped>
.usage { font-variant-numeric: tabular-nums; }
.usage-toolbar, .periods, .refresh, .split, nav { display: flex; align-items: center; }
.usage-toolbar { justify-content: space-between; margin-bottom: 14px; }
.periods { padding: 3px; border-radius: 10px; background: #e9edf6; }
.periods button, .refresh {
  font: inherit; font-size: 13px; border: none; border-radius: 7px;
  background: transparent; color: #495977; padding: 7px 16px; cursor: pointer;
}
.periods button[aria-pressed="true"] {
  color: var(--blue-dark); background: white; font-weight: 600;
  box-shadow: 0 1px 4px #18294b18;
}
.refresh { gap: 6px; color: var(--blue-dark); padding: 7px; }
.refresh svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; }
.summary {
  display: grid; grid-template-columns: 1.1fr 1fr; gap: 20px;
  background: linear-gradient(115deg, #fff 35%, #f2f5ff);
}
.summary > div { display: grid; gap: 8px; color: #5b6882; font-size: 13px; }
.summary > div + div { padding-left: 26px; border-left: 1px solid #dfe4f6; }
.summary strong { color: #182748; font-size: clamp(22px, 3vw, 30px); letter-spacing: -.025em; }
.summary > div + div strong { color: var(--blue-dark); }
.split { flex-wrap: wrap; gap: 6px 16px; }
summary { font-size: 15px; font-weight: 600; cursor: pointer; }
summary::marker { color: var(--blue); }
.usage-list .account-sub { font-size: 13px; margin-top: 6px; }
.table-wrap { overflow-x: auto; margin-top: 16px; }
table { border-collapse: collapse; width: 100%; text-align: right; font-size: 13px; }
th, td { padding: 13px 10px; white-space: nowrap; }
th { color: #5b6882; background: var(--bg); font-weight: 500; }
tr + tr { border-top: 1px solid #edf0f6; }
th:first-child, td:first-child { text-align: left; }
.usage-list td:first-child { width: 100%; min-width: 150px; max-width: 280px; white-space: normal; }
td a {
  color: var(--text); text-decoration: none; overflow-wrap: anywhere; line-height: 1.6;
  display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden;
}
td a:hover { color: var(--blue-dark); text-decoration: underline; }
nav { justify-content: flex-end; gap: 14px; padding-top: 14px; border-top: 1px solid var(--border); font-size: 13px; }
nav button { padding: 7px 12px; font-size: 13px; }
.empty { margin: 32px 0 12px; font-size: 14px; text-align: center; color: var(--text-dim); }
@media (max-width: 620px) {
  .summary { grid-template-columns: 1fr; }
  .summary > div + div { padding: 16px 0 0; border: 0; border-top: 1px solid var(--border); }
  .periods button { padding: 7px 11px; }
  .usage .card { padding: 16px; }
}
</style>
