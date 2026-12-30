<script setup>
import { useRouter } from 'vue-router';
import { useTask } from '../composables/useTask.js';
import { fmtDate, taskStatusText } from '../lib/format.js';
import { formats, modeName } from '../lib/strategy.js';
import CostStats from '../components/CostStats.vue';
import ResearchProgress from '../components/ResearchProgress.vue';
import ResearchReport from '../components/ResearchReport.vue';

const props = defineProps({ id: String });
const router = useRouter();
const { task, progress, active, elapsed, action, error, perform, reload } = useTask(props.id);

async function restart() {
  const id = await perform('restart');
  if (id) router.push({ name: 'task', params: { id } });
}
</script>

<template>
  <div v-if="error" class="error" role="alert">
    {{ error }}
    <button class="retry-btn" @click="error = ''; reload()">刷新</button>
  </div>
  <template v-if="task">
    <header class="history-head">
      <RouterLink class="back-link" to="/">← 返回新研究</RouterLink>
      <h1>{{ task.question }}</h1>
      <p class="muted" role="status">
        {{ fmtDate(task.created_at) }} · {{ taskStatusText(task.status) }}
      </p>
      <div class="mode-summary">
        <b>{{ modeName(task) }}</b>
        <template v-if="task.research_config">
          <span v-for="([title, choices], key) in formats" :key="key" :title="title">{{ choices[task.research_config[key]] }}</span>
          <template v-if="task.research_config.max_sub_questions">
            <span>最多 {{ task.research_config.max_sub_questions }} 个子问题</span>
            <span>每位研究员最多 {{ task.research_config.researcher_steps }} 步</span>
            <span>{{ task.research_config.max_critic_rounds ? '最多审核 ' + task.research_config.max_critic_rounds + ' 轮' : '不审核' }}</span>
          </template>
        </template>
      </div>
      <div v-if="task.status !== 'done'" class="input-actions">
        <button v-if="active" class="btn-ghost" :disabled="!!action" @click="perform('cancel')">
          {{ action === 'cancel' ? '取消中…' : '取消研究' }}
        </button>
        <button v-else-if="task.stage" class="btn-primary" :disabled="!!action" @click="perform('resume')">
          {{ action ? '提交中…' : '继续研究' }}
        </button>
        <button v-else class="btn-primary" :disabled="!!action" @click="restart">
          {{ action ? '提交中…' : '重新研究' }}
        </button>
      </div>
    </header>
    <p v-if="progress.notice" class="notice">{{ progress.notice }}</p>
    <ResearchProgress :skip-review="task.research_config?.max_critic_rounds === 0" :progress="progress" :elapsed="active ? elapsed : undefined" />
    <CostStats :stats="progress.stats" />
    <ResearchReport
      v-if="progress.report"
      :report="progress.report"
      :sources="task.sources"
      :streaming="active"
      :elapsed="elapsed"
    />
  </template>
  <p v-else-if="!error" class="muted">正在加载研究任务…</p>
</template>

<style scoped>
.mode-summary { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin: 14px 0; font-size: 12px; color: #56627b; }
.mode-summary b, .mode-summary span { border-radius: 7px; padding: 5px 9px; background: white; border: 1px solid var(--border); }
.mode-summary b { background: var(--blue-soft); border-color: transparent; color: var(--blue-dark); }
</style>
