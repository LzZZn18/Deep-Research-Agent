<script setup>
import { computed, ref, watch } from 'vue';
import { useRouter, useRoute } from 'vue-router';
import { request } from '../lib/api.js';
import { jsonBody } from '../lib/http.js';
import { subscribeEvents } from '../lib/sse.js';
import { accountTime } from '../lib/format.js';
import { labels } from '../lib/strategy.js';
import { activeRun, states, summary, dims } from '../lib/evaluation.js';
import DatasetEditor from '../components/evaluation/DatasetEditor.vue';
import RunForm from '../components/evaluation/RunForm.vue';
import RunReport from '../components/evaluation/RunReport.vue';
import '../evaluation.css';

const tabs = { overview:'评测概览', datasets:'评测集', runs:'评测任务', compare:'实验对比' };
const route = useRoute(), router = useRouter();
const page = computed(() => route.query.run ? 'detail' : route.query.tab || 'overview');
const catalog = ref(null), run = ref(null), error = ref(''), busy = ref(false), revision = ref(0);
const selected = ref([]), comparison = ref([]);
const runs = computed(() => catalog.value?.runs || []);
const available = computed(() => runs.value.filter(r => ['done','partial'].includes(r.status)));
const overview = computed(() => ({
  '评测集': catalog.value.datasets.length, '评测任务': runs.value.length,
  '执行中': runs.value.filter(activeRun).length, '最近一次评分': runs.value.find(r=>r.score!=null)?.score ?? '—',
}));
const sameSet = computed(() => new Set(comparison.value.map(r=>r.config.dataset_id + '/' + r.config.version)).size === 1);
const api = '/evaluations';
const path = id => api + '/runs/' + id;

function go(tab, id) {
  router.push({ path:'/evaluations', query: tab==='detail' ? {run:id} : {tab, set:id} });
}
async function act(fn) {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try { await fn(); }
  catch (e) { error.value = e.status === 422 ? '参数格式不正确，请核对题目字段、轮次和并发数量。' : e.message; window.scrollTo(0,0); }
  finally { busy.value = false; }
}
function save(id, data, done) {
  act(async ()=>{
    await request(api+'/datasets'+(id?'/'+id:''), jsonBody(data,id?'PUT':'POST'));
    done();
    revision.value++;
  });
}
function remove(s) {
  if (!window.confirm('删除「'+s.name+'」？已有评测报告会保留。')) return;
  act(async ()=>{
    await request(api+'/datasets/'+s.id, {method:'DELETE'});
    revision.value++;
  });
}
function start(data) {
  act(async ()=>{
    const result = await request(api+'/runs',jsonBody(data));
    go('detail',result.id);
  });
}
function control(action,item) {
  if (!window.confirm(action==='cancel' ? '停止评测并保留已完成的结果？' : '继续执行将调用真实模型，可能产生费用。确认继续？')) return;
  act(async ()=>{
    await request(path(run.value.id)+'/'+action+(item?'?item='+item:''),{method:'POST'});
    revision.value++;
  });
}
function compare() {
  act(async ()=>{
    const list = await Promise.all(selected.value.map(id=>request(path(id))));
    comparison.value = list.map(r=>({...r,...summary(r)}));
  });
}

watch([()=>route.fullPath, revision], async (_,__,cleanup)=>{
  const controller = new AbortController();
  const signal = controller.signal;
  let stream, timer;
  cleanup(()=>{controller.abort();stream?.abort();clearTimeout(timer);});
  run.value = null;
  error.value = '';
  selected.value = [];
  comparison.value = [];
  const id = route.query.run;
  if (id && !/^[0-9]+$/.test(String(id))) { error.value = '无效的评测编号'; return; }
  async function load() {
    try {
      const result = await request(id?path(id):api,{signal});
      if (signal.aborted) return;
      if (!id) {
        catalog.value = result;
        if (['runs','overview'].includes(page.value) && result.runs.some(activeRun)) timer=setTimeout(load,5000);
        return;
      }
      run.value = result;
      if (!activeRun(result)) return;
      stream = subscribeEvents(id,(event,data)=>{
        if (signal.aborted || event!=='progress') return;
        if (activeRun(data)) Object.assign(run.value,data);
        else { stream.abort(); load(); }
      },()=>{ if (!signal.aborted) timer=setTimeout(load,2500); },path(id)+'/events');
    } catch (e) { if (!signal.aborted) error.value=e.message; }
  }
  await load();
}, {immediate:true});
</script>

<template>
  <section class="lab">
    <header>
      <div><h1>评测中心</h1><small>研究质量与资源消耗 · 独立评测库</small></div>
      <button class="primary" v-if="page!=='new'" @click="go('new')">＋ 新建评测</button>
    </header>
    <nav>
      <button v-for="(name,key) in tabs" :key="key" :aria-current="page===key || key==='runs' && page==='detail' ? 'page':undefined" @click="go(key)">{{ name }}</button>
    </nav>
    <p v-if="error" role="alert">{{ error }} <button @click="revision++">重新加载</button></p>
    <RunReport v-if="run" :run="run" :busy="busy" @control="control"/>
    <p v-else-if="!catalog || page==='detail'" role="status">{{ error ? '' : '正在加载…' }}</p>
    <DatasetEditor v-else-if="page==='datasets'" :sets="catalog.datasets" :busy="busy" @save="save" @remove="remove" @run="id=>go('new',id)"/>
    <RunForm v-else-if="page==='new'" :catalog="catalog" :busy="busy" :selected="Number(route.query.set)" @start="start" @datasets="go('datasets')"/>
    <template v-else-if="page==='compare'">
      <article>
        <header><h2>选择 2–4 个实验</h2><button class="primary" :disabled="busy || selected.length<2" @click="compare">对比实验</button></header>
        <p v-if="available.length<2">完成至少两次评测后即可对比。建议使用同一题集版本、相同轮次和裁判模型。</p>
        <label class="run-choice" v-for="r in available" :key="r.id">
          <input type="checkbox" v-model="selected" :value="r.id" :disabled="selected.length>=4 && !selected.includes(r.id)" @change="comparison=[]">
          #{{ r.id }} {{ r.name }} · {{ r.config.dataset }} v{{ r.config.version }} · {{ labels[r.config.mode] }}
        </label>
      </article>
      <article v-if="comparison.length">
        <h2>实验指标对比</h2>
        <p v-if="!sameSet">题集或版本不同，请谨慎解读差异。仅同版本题集支持逐题对比。</p>
        <div class="scroll"><table>
          <thead><tr><th>指标</th><th v-for="r in comparison" :key="r.id">#{{ r.id }} {{ r.name }}</th></tr></thead>
          <tbody>
            <tr><th>研究模式</th><td v-for="r in comparison" :key="r.id">{{ labels[r.config.mode] }}</td></tr>
            <tr v-for="(label,k) in {model:'研究模型',judge_model:'裁判模型',repeats:'重复轮次',code:'代码版本',prompts:'提示词版本'}" :key="k">
              <th>{{ label }}</th><td v-for="r in comparison" :key="r.id">{{ k==='judge_model' && !r.config.judge ? '关闭' : r.config[k] }}</td>
            </tr>
            <tr v-for="(_,k) in comparison[0].metrics" :key="k"><th>{{ k }}</th>
              <td v-for="r in comparison" :key="r.id">{{ r.metrics[k] }}</td></tr>
            <tr v-for="(name,i) in Object.values(dims)" :key="name"><th>{{ name }}</th>
              <td v-for="r in comparison" :key="r.id">{{ r.dimensions[i]?.toFixed(2) ?? '—' }}</td></tr>
            <template v-if="sameSet">
              <tr v-for="item in comparison[0].items" :key="item.id"><th :title="item.question.question">第 {{ item.position }} 题 · 第 {{ item.repeat }} 轮</th>
                <td v-for="r in comparison" :key="r.id">{{ r.items.find(x=>x.position===item.position && x.repeat===item.repeat)?.score?.total ?? '—' }}</td></tr>
            </template>
          </tbody>
        </table></div>
      </article>
    </template>
    <template v-else>
      <div v-if="page==='overview'" class="metric-grid">
        <article v-for="(v,k) in overview" :key="k"><small>{{ k }}</small><strong>{{ v }}</strong></article>
      </div>
      <article>
        <header><h2>{{ page==='overview'?'最近实验':'所有评测任务' }}</h2><button @click="revision++">刷新</button></header>
        <div v-if="!runs.length" class="intro">
          <h2>从第一组基线开始</h2>
          <p>先查看内置题集，或新建一道题试跑。完成后可查看五维评分、引用检查与模型消耗。</p>
          <button @click="go('datasets')">查看评测集 →</button>
        </div>
        <button v-for="r in runs.slice(0,page==='overview'?5:undefined)" :key="r.id" class="row" @click="go('detail',r.id)">
          <div><b>{{ r.name }}</b><small>{{ r.config.dataset }} v{{ r.config.version }} · {{ labels[r.config.mode] }} · {{ accountTime(r.created_at) }}</small></div>
          <span class="badge" :class="r.status">{{ states[r.status] }} {{ r.done }}/{{ r.total }}</span>
          <strong>{{ r.score==null?'—':r.score+' 分' }} ›</strong>
        </button>
      </article>
    </template>
  </section>
</template>
