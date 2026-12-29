<script setup>
import UserMenu from './UserMenu.vue';
import { useTasksStore } from '../stores/tasks.js';
import { fmtDate, taskStatusText } from '../lib/format.js';

const store = useTasksStore();
</script>

<template>
  <aside class="sidebar">
    <div class="sidebar-logo">Deep<span class="grad">Research</span></div>
    <button class="btn-new" @click="$router.push('/')">＋ 新研究</button>
    <div v-if="store.queueStats" class="queue-stats">
      <span class="queue-badge">排队 {{ store.queueStats.tasks.pending || 0 }}</span>
      <span class="queue-badge running">进行中 {{ store.queueStats.tasks.running || 0 }}</span>
    </div>
    <div class="sidebar-title">我的研究</div>
    <div class="history-list">
      <div v-if="!store.tasks.length" class="history-empty">暂无历史记录</div>
      <RouterLink
        v-for="t in store.tasks"
        :key="t.id"
        class="history-item"
        active-class="active"
        :to="{ name: 'task', params: { id: t.id } }"
      >
        <div class="history-q">{{ t.question }}</div>
        <div class="history-meta">
          <span class="dot" :class="t.status"></span>
          {{ fmtDate(t.created_at) }} · {{ taskStatusText(t.status) }}
        </div>
      </RouterLink>
    </div>
    <UserMenu />
  </aside>
</template>
