import { createRouter, createWebHistory } from 'vue-router';
import { useAuthStore } from '../stores/auth.js';

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: () => import('../views/Login.vue'), meta: { public: true } },
    { path: '/register', component: () => import('../views/Register.vue'), meta: { public: true } },
    { path: '/', component: () => import('../views/NewResearch.vue') },
    { path: '/tasks/:id(\\d+)', name: 'task', component: () => import('../views/TaskDetail.vue'), props: true },
    { path: '/evaluations', component: () => import('../views/Evaluation.vue') },
    { path: '/dashboard', component: () => import('../views/Dashboard.vue') },
    { path: '/profile', component: () => import('../views/Profile.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: (to, from) => to.path === from.path ? false : { top: 0 },
});

router.beforeEach(async to => {
  const auth = useAuthStore();
  await auth.restore();
  if (!auth.user && !to.meta.public) return { path: '/login', query: { redirect: to.fullPath } };
  if (auth.user && to.meta.public) return '/';
});

export function destination(value) {
  return typeof value === 'string' && /^\/(?:tasks\/\d+|profile|dashboard|evaluations)?(?:[?#].*)?$/.test(value) ? value : '/';
}

export default router;
