<script setup>
import { computed, ref, watch } from 'vue';
import { request } from '../lib/api.js';
import { taskStatusText } from '../lib/format.js';
import { agentOption, trendOption, duration, tokens, money, percent } from '../lib/dashboard.js';
import { labels } from '../lib/strategy.js';
import AnalysisChart from '../components/AnalysisChart.vue';
import AnalysisList from '../components/AnalysisList.vue';
import '../dashboard.css';

const periods = { all: '全部', '7d': '近 7 天', '30d': '近 30 天', custom: '自定义' };
const today = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date());
const period = ref('all'), start = ref(today()), end = ref(today()), refresh = ref(0);
const data = ref(null), error = ref(false), status = ref('');
const trend = ref('tokens'), agent = ref('tokens');
const query = computed(() => {
  if (period.value !== 'custom') return 'period=' + period.value;
  if (!start.value || !end.value || end.value < start.value || end.value > today()) return '';
  return new URLSearchParams({ period: 'custom', start: start.value, end: end.value }).toString();
});
watch([query, refresh], async ([params], _, cleanup) => {
  const controller = new AbortController();
  cleanup(() => controller.abort());
  data.value = null;
  status.value = '';
  error.value = false;
  if (!params) return;
  try {
    const result = await request('/dashboard/overview?' + params, { signal: controller.signal });
    if (!controller.signal.aborted) data.value = result;
  } catch {
    if (!controller.signal.aborted) error.value = true;
  }
}, { immediate: true });

const cards = [
  ['tokens', 'Token 消耗', tokens, '#4d6bfe'],
  ['cost', '预估费用', money, '#0b9d87'],
  ['avg_ms', '平均研究耗时', duration, '#8964dd'],
  ['success', '任务成功率', percent, '#e59835'],
];
function points(key) {
  const values = data.value.trends.map(r => r[key]).filter(n => n != null);
  if (values.length < 2) return '';
  const high = Math.max(...values), low = Math.min(...values);
  return values.map((n, i) => (i * 100 / (values.length - 1)) + ',' +
    (high === low ? 12 : 22 - (n - low) * 20 / (high - low))).join(' ');
}
const usageChart = computed(() => trendOption(data.value.trends, trend.value));
const timeChart = computed(() => trendOption(data.value.trends, 'duration'));
const agentChart = computed(() => agentOption(data.value.agents, agent.value));
const colors = { done: '#14ae98', failed: '#ed7879', cancelled: '#a5b2ca' };
</script>

<template>
  <section class="analytics">
    <header>
      <div><h1>数据分析</h1><small>个人研究概览 · 北京时间</small></div>
      <div class="filters">
        <div class="switches">
          <button v-for="(label, key) in periods" :key="key" :aria-pressed="period === key" @click="period = key">{{ label }}</button>
        </div>
        <button class="outline" @click="refresh++">↻ 刷新</button>
      </div>
    </header>
    <div v-if="period === 'custom'" class="filters dates">
      <input v-model="start" type="date" aria-label="开始日期" :max="today()"> 至
      <input v-model="end" type="date" aria-label="结束日期" :max="today()">
    </div>
    <article v-if="!query" role="alert">请选择有效的起止日期，结束日期不能晚于今天。</article>
    <article v-else-if="error" role="alert">数据加载失败，请稍后重试。<button class="outline" @click="refresh++">重试</button></article>
    <div v-else-if="!data" class="plots loading" role="status" aria-label="正在加载数据">
      <article v-for="i in 4" :key="i"></article>
    </div>
    <article v-else-if="!data.trends.length" class="empty">
      <h2>所选时间内暂无数据</h2>
      <p>模型调用或任务结束后，刷新即可查看分析。</p>
      <RouterLink to="/">发起新研究 →</RouterLink>
    </article>
    <template v-else>
      <div class="kpis">
        <article v-for="[key, label, format, color] in cards" :key="key">
          <small>{{ label }}</small>
          <strong>{{ format(data.summary[key]) }}</strong>
          <svg viewBox="0 0 100 24" preserveAspectRatio="none" aria-hidden="true">
            <polyline :points="points(key)" fill="none" :stroke="color" stroke-width="2" vector-effect="non-scaling-stroke"/>
          </svg>
        </article>
      </div>
      <div class="plots">
        <article>
          <header><h2>消耗趋势</h2>
            <div class="switches">
              <button :aria-pressed="trend === 'tokens'" @click="trend = 'tokens'">Token</button>
              <button :aria-pressed="trend === 'cost'" @click="trend = 'cost'">费用</button>
            </div>
          </header>
          <AnalysisChart v-if="data.agents.length" :option="usageChart" aria-label="每日输入输出 Token 或费用趋势"/>
          <p v-else class="empty">暂无模型调用</p>
          <small>输入 {{ tokens(data.summary.prompt_tokens) }} · 输出 {{ tokens(data.summary.completion_tokens) }} Token</small>
        </article>
        <article>
          <header><h2>智能体占比</h2>
            <select v-model="agent" aria-label="占比指标">
              <option value="tokens">Token</option><option value="cost">费用</option><option value="ms">模型耗时</option>
            </select>
          </header>
          <AnalysisChart v-if="agentChart.series[0].data.length" :option="agentChart" aria-label="智能体资源占比"/>
          <p class="empty" v-else>暂无此项消耗</p>
          <small>研究员合并展示，模型耗时按调用累加。</small>
        </article>
        <article>
          <header><h2>研究耗时</h2><small>仅已完成任务</small></header>
          <AnalysisChart v-if="data.summary.avg_ms != null" :option="timeChart" aria-label="每日平均与最长研究耗时"/>
          <p class="empty" v-else>暂无已完成任务</p>
          <small>平均耗时　简单问答 {{ duration(data.modes.simple) }} · 深度研究 {{ duration(data.modes.research) }}</small>
        </article>
        <article>
          <header><h2>任务状态</h2><small>点击查看明细</small></header>
          <div v-if="data.status.done != null" class="statuses">
            <button v-for="(color, key) in colors" :key="key" :aria-pressed="status === key"
              :disabled="!data.status[key]" @click="status = status === key ? '' : key">
              {{ taskStatusText(key) }} <b>{{ percent(data.status[key]) }}</b>
              <span><i :style="{ background: color, width: data.status[key] * 100 + '%' }"></i></span>
            </button>
          </div>
          <p v-else class="empty">暂无已结束任务</p>
          <small>状态占比包含取消，成功率仅比较完成与失败。</small>
        </article>
      </div>
      <article v-if="data.comparison?.length">
        <header><h2>研究模式对比</h2><small>按实际执行策略归类</small></header>
        <div class="strategy-scroll">
          <table>
            <thead><tr><th>模式</th><th>平均耗时</th><th>平均 Token</th><th>平均费用</th><th>成功率</th></tr></thead>
            <tbody><tr v-for="row in data.comparison" :key="row.strategy">
              <th>{{ row.strategy === 'auto' ? '自动（未定）' : labels[row.strategy] }}</th>
              <td>{{ duration(row.avg_ms) }}</td>
              <td>{{ row.avg_tokens == null ? '—' : tokens(Math.round(row.avg_tokens)) }}</td>
              <td>{{ row.avg_cost == null ? '—' : money(row.avg_cost) }}</td>
              <td>{{ percent(row.success) }}</td>
            </tr></tbody>
          </table>
        </div>
        <small>平均消耗按所选期间有模型调用的任务计算，耗时仅统计已完成任务。旧记录归入历史模式。</small>
      </article>
      <AnalysisList :query="query" :status="status" @back="status = ''"/>
      <footer>
        用量按模型调用日期统计，任务按最终结束日期统计。趋势只显示有记录的日期。已删除任务保留统计，隐藏标题与链接。
        <br>研究耗时累计各轮运行时间，不含排队和暂停。
        <template v-if="data.estimated">含历史估算值，旧任务按创建至最后更新时间估算，可能包含等待时间。</template>
      </footer>
    </template>
  </section>
</template>

<style scoped>
.strategy-scroll { overflow-x: auto; margin-bottom: 10px; }
table { width: 100%; border-collapse: collapse; white-space: nowrap; font-size: 13px; }
td, th { padding: 12px; text-align: right; border-bottom: 1px solid var(--border); }
thead { background: var(--bg); color: var(--text-dim); }
th:first-child { text-align: left; }
</style>
