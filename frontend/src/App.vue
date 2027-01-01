<script setup>
import { watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import TaskSidebar from './components/TaskSidebar.vue';
import { useTasksStore } from './stores/tasks.js';
import { useAuthStore } from './stores/auth.js';

const store = useTasksStore();
const auth = useAuthStore();
const router = useRouter();
const route = useRoute();

watch(() => auth.user?.id, (id, previous, cleanup) => {
  store.clear();
  if (!id) {
    if (previous && !route.meta.public) router.replace('/login');
    return;
  }
  store.refresh();
  const timer = setInterval(store.refresh, 5000);
  cleanup(() => clearInterval(timer));
}, { immediate: true });
</script>

<template>
  <RouterView v-if="route.meta.public" />
  <div v-else-if="auth.user" :key="auth.user.id" class="app">
    <TaskSidebar />
    <main class="main">
      <div class="page" :class="{ 'dashboard-page': ['/dashboard','/evaluations'].includes(route.path) }">
        <RouterView :key="route.path" />
      </div>
    </main>
  </div>
</template>
