<script setup>
import { computed, ref } from 'vue';

const props = defineProps({ stats: Object });
const showStats = ref(false);

const byAgentRows = computed(() => {
  const s = props.stats;
  if (!s || !s.by_agent) return [];
  return Object.entries(s.by_agent).map(([agent, v]) => ({
    agent: agentLabel(agent),
    tokens: v.tokens,
    cost: v.cost,
    duration_ms: v.duration_ms,
    calls: v.calls,
  }));
});

function agentLabel(a) {
  if (a === 'planner') return '规划';
  if (a === 'writer') return '撰写';
  if (a === 'critic') return '审核';
  const m = /^researcher-(\d+)$/.exec(a);
  if (m) return `研究员 ${m[1]}`;
  return a;
}

function fmtTokens(n) {
  if (n >= 1000000) return (n / 1000000).toFixed(2) + 'M';
  if (n >= 1000) return (n / 1000).toFixed(1) + 'k';
  return String(n || 0);
}

function fmtCost(c) {
  if (!c) return '0';
  return c >= 0.01 ? c.toFixed(2) : c.toFixed(4);
}

function fmtMs(ms) {
  if (ms >= 1000) return (ms / 1000).toFixed(1) + 's';
  return (ms || 0) + 'ms';
}
</script>

<template>
  <section v-if="stats && stats.calls" class="card stats-card">
    <button class="stats-toggle-btn" @click="showStats = !showStats">
      <span class="card-title"><span class="icon">📊</span> 成本 / 耗时统计</span>
      <span v-if="!showStats" class="stats-inline">
        总 Token {{ fmtTokens(stats.total_tokens) }} · ¥{{ fmtCost(stats.total_cost) }} · {{ fmtMs(stats.total_duration_ms) }}
      </span>
      <span class="stats-arrow">{{ showStats ? '▾' : '▸' }}</span>
    </button>
    <template v-if="showStats">
      <div class="stats-summary">
        <div class="stat">
          <span class="stat-num">{{ fmtTokens(stats.total_tokens) }}</span>
          <span class="stat-label">总 Token</span>
        </div>
        <div class="stat">
          <span class="stat-num">¥{{ fmtCost(stats.total_cost) }}</span>
          <span class="stat-label">总成本</span>
        </div>
        <div class="stat">
          <span class="stat-num">{{ fmtMs(stats.total_duration_ms) }}</span>
          <span class="stat-label">总耗时</span>
        </div>
        <div class="stat">
          <span class="stat-num">{{ stats.calls }}</span>
          <span class="stat-label">调用次数</span>
        </div>
      </div>
      <table v-if="byAgentRows.length" class="stats-table">
        <thead>
          <tr><th>Agent</th><th>Token</th><th>成本</th><th>耗时</th><th>调用</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in byAgentRows" :key="r.agent">
            <td>{{ r.agent }}</td>
            <td>{{ fmtTokens(r.tokens) }}</td>
            <td>¥{{ fmtCost(r.cost) }}</td>
            <td>{{ fmtMs(r.duration_ms) }}</td>
            <td>{{ r.calls }}</td>
          </tr>
        </tbody>
      </table>
    </template>
  </section>
</template>
