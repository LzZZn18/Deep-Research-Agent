<script setup>
import { onUnmounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { createResearch, request } from '../lib/api.js';
import { useTasksStore } from '../stores/tasks.js';

import ResearchSettings from '../components/ResearchSettings.vue';
import { defaults, sameSettings } from '../lib/strategy.js';

const mode = ref('auto');
const options = ref(defaults());
const router = useRouter();
const store = useTasksStore();
const question = ref('');
const submitting = ref(false);
const error = ref('');
let disposed = false;
onUnmounted(() => { disposed = true; });

async function submit() {
  const q = question.value.trim();
  if (!q || submitting.value) return;
  submitting.value = true;
  error.value = '';
  try {
    const match = await request('/tasks/lookup?question=' + encodeURIComponent(q)).catch(() => null);
    if (disposed) return;
    const reuse = sameSettings(match?.task, mode.value, options.value) && window.confirm(
      '该问题已有研究结果，是否直接查看？\n「确定」= 复用旧结果\n「取消」= 重新研究一遍'
    );
    const id = reuse ? match.task.id : (await createResearch(q, mode.value, options.value)).task_id;
    store.refresh();
    if (!disposed) router.push({ name: 'task', params: { id } });
  } catch (e) {
    error.value = e.message;
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <header class="hero">
    <div class="hero-badge">Multi-Agent · Deep Research</div>
    <h1 class="logo">Deep<span class="grad">Research</span></h1>
    <p class="tagline">Planner → Researcher → Writer ⇄ Critic</p>
  </header>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <form class="input-card" @submit.prevent="submit">
    <textarea
      v-model="question"
      :disabled="submitting"
      placeholder="输入你的研究问题…（Ctrl+Enter 提交）"
      @keydown.ctrl.enter.prevent="submit"
    ></textarea>
    <ResearchSettings v-model:mode="mode" v-model:options="options" :disabled="submitting">
      <button class="btn-primary" :disabled="submitting || !question.trim()">
        {{ submitting ? '提交中…' : '开始研究' }}
      </button>
    </ResearchSettings>
  </form>
</template>

<style scoped>
.btn-primary { margin-left: auto; }
@media(max-width: 520px) { .btn-primary { width: 100%; margin-top: 10px; } }
</style>
