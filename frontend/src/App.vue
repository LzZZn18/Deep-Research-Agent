<script setup>
import { onUnmounted } from 'vue';
import TaskSidebar from './components/TaskSidebar.vue';
import { useTasksStore } from './stores/tasks.js';

const store = useTasksStore();
store.refresh();
const timer = setInterval(store.refresh, 5000);
onUnmounted(() => clearInterval(timer));
</script>

<template>
  <div class="app">
    <TaskSidebar />
    <main class="main">
      <div class="page">
        <RouterView :key="$route.path" />
      </div>
    </main>
  </div>
</template>
