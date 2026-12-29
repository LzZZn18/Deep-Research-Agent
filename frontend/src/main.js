import { createApp } from 'vue';
import { createPinia } from 'pinia';
import { createRouter, createWebHistory } from 'vue-router';
import App from './App.vue';
import NewResearch from './views/NewResearch.vue';
import TaskDetail from './views/TaskDetail.vue';
import './style.css';

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: NewResearch },
    { path: '/tasks/:id(\\d+)', name: 'task', component: TaskDetail, props: true },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({ top: 0 }),
});

createApp(App).use(createPinia()).use(router).mount('#app');
