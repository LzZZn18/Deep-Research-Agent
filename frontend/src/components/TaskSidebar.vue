<script setup>
import UserMenu from './UserMenu.vue';
import { useTasksStore } from '../stores/tasks.js';
import TaskHistory from './TaskHistory.vue';

const store = useTasksStore();
</script>

<template>
  <aside class="sidebar">
    <div class="sidebar-logo">Deep<span class="grad">Research</span></div>
    <button class="btn-new" @click="$router.push('/')">＋ 新研究</button>
    <RouterLink to="/dashboard" class="analytics-link">
      <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
        <path d="M3 16h14M5 12V9m5 3V3m5 9V6"/>
      </svg>
      数据分析
    </RouterLink>
    <RouterLink to="/evaluations" class="analytics-link">
      <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true">
        <path d="M6 2h8M8 2v6l-5 8q-.5 2 2 2h10q2.5 0 2-2l-5-8V2M6 12h8"/>
      </svg>
      评测中心
    </RouterLink>
    <div v-if="store.queueStats" class="queue-stats">
      <span class="queue-badge">排队 {{ store.queueStats.tasks.pending || 0 }}</span>
      <span class="queue-badge running">进行中 {{ store.queueStats.tasks.running || 0 }}</span>
    </div>
    <TaskHistory />
    <UserMenu />
  </aside>
</template>

<style scoped>
.analytics-link {
  display: flex; align-items: center; gap: 9px; margin: -8px 0 14px;
  padding: 9px 12px; border-radius: 9px; color: #485472;
  text-decoration: none; font-size: 14px; font-weight: 600;
}
.analytics-link:hover, .analytics-link.router-link-active { color: var(--blue-dark); background: var(--blue-soft); }
</style>
