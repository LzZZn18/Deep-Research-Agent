<script setup>
import { computed, ref } from 'vue';
import { fmtElapsed } from '../lib/format.js';

const props = defineProps({ progress: Object, elapsed: Number, skipReview: Boolean });
const showTools = ref(false);
const stages = computed(() => ['规划', '研究', '撰写', '审核', '完成'].map((label, i) => ({
  label, index: i,
  status: i < props.progress.step ? 'done'
    : i === props.progress.step && props.elapsed != null ? 'active' : 'pending',
})).filter(s => !props.skipReview || s.index !== 3));

function statusLabel(status) {
  return { done: '完成', running: '研究中', pending: '待开始', stopped: '已中断' }[status];
}
</script>

<template>
  <section v-if="progress.plan && progress.plan.complexity !== 'simple'" class="card">
    <div class="stepper-row">
      <div class="stepper-track">
        <template v-for="(s, i) in stages" :key="s.label">
          <div class="step" :class="s.status">
            <div class="step-dot">
              <span v-if="s.status === 'done'">✓</span>
              <span v-else>{{ i + 1 }}</span>
            </div>
            <div class="step-label">{{ s.label }}</div>
          </div>
          <div
            v-if="i < stages.length - 1"
            class="step-line"
            :class="{ done: s.status === 'done' }"
          ></div>
        </template>
      </div>
      <div v-if="elapsed != null" class="elapsed">⏱ {{ fmtElapsed(elapsed) }}</div>
    </div>
  </section>

  <section v-if="progress.plan" class="card">
    <h2 class="card-title"><span class="icon">📋</span> 研究计划</h2>
    <p v-if="progress.plan.complexity === 'simple'" class="muted">简单问题，直接回答</p>
    <ul v-else class="plan-list">
      <li v-for="(sq, i) in progress.plan.sub_questions" :key="i" class="plan-item">
        <span class="idx">{{ String(i + 1).padStart(2, '0') }}</span>
        <span>{{ sq }}</span>
      </li>
    </ul>
  </section>

  <section v-if="progress.researchers.length" class="card">
    <h2 class="card-title"><span class="icon">🔍</span> 研究员</h2>
    <div v-for="r in progress.researchers" :key="r.index" class="agent-row">
      <span class="dot" :class="r.status"></span>
      <span class="agent-q">{{ r.sub_question }}</span>
      <span class="agent-state">{{ statusLabel(r.status) }}</span>
    </div>
  </section>

  <section v-if="progress.criticRounds.length" class="card">
    <h2 class="card-title"><span class="icon">✅</span> 审核</h2>
    <div v-for="c in progress.criticRounds" :key="c.round" class="critic-row">
      <span class="round">第 {{ c.round }} 轮</span>
      <span class="badge" :class="c.approved ? 'ok' : 'fail'">
        {{ c.approved ? '通过' : '打回' }}
      </span>
      <span v-if="!c.approved && c.feedback" class="feedback">{{ c.feedback }}</span>
    </div>
  </section>

  <section v-if="progress.toolLogs.length" class="card">
    <button class="log-toggle" @click="showTools = !showTools">
      {{ showTools ? '▾' : '▸' }} 工具日志 · {{ progress.toolLogs.length }}
    </button>
    <pre v-if="showTools" class="log-panel">{{ progress.toolLogs.join('\n') }}</pre>
  </section>
</template>
