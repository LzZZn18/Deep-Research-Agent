<script setup>
import { computed } from 'vue';
import { use } from 'echarts/core';
import { RadarChart } from 'echarts/charts';
import { RadarComponent } from 'echarts/components';
import { summary, dims, states, download, reportCsv, activeRun } from '../../lib/evaluation.js';
import { labels } from '../../lib/strategy.js';
import { money, tokens } from '../../lib/dashboard.js';
import { agentLabel, accountTime } from '../../lib/format.js';
import MarkdownView from '../MarkdownView.vue';
import AnalysisChart from '../AnalysisChart.vue';

use([RadarChart, RadarComponent]);
const props = defineProps({ run: Object, busy: Boolean });
const emit = defineEmits(['control']);
const elapsed = computed(() => {
  const seconds = Math.max(0, Math.floor((Date.parse(props.run.updated_at)-Date.parse(props.run.created_at))/1000));
  return Math.floor(seconds/60)+' 分 '+seconds%60+' 秒';
});
const active = computed(() => activeRun(props.run));
const finished = computed(() => props.run.items.filter(r => ['done','timeout','failed'].includes(r.status)).length);
const failed = computed(() => props.run.items.some(r=>['failed','timeout'].includes(r.status)));
const result = computed(() => summary(props.run));
const charts = computed(() => {
  const { scored, agents, dimensions } = result.value;
  const pairs = Object.values(dims).map((name,i)=>({name,max:5,value:dimensions[i]})).filter(p=>p.value!=null);
  const theme = { color: ['#4d6bfe','#15aa96','#f8b54a','#9a76ed','#63b6ea'], tooltip: { confine:true, renderMode:'richText' } };
  function bar(labels, values, color, max) {
    return { ...theme, grid:{ left:38, right:12, bottom:36, top:18 }, xAxis:{ type:'category',data:labels },
      yAxis:{ type:'value',max,minInterval:1 }, series:[{type:'bar',data:values,barMaxWidth:36,itemStyle:{color,borderRadius:[5,5,0,0]}}] };
  }
  const charts = {};
  if (pairs.length>=3) charts['维度均分 · 满分 5'] = { ...theme, radar: { radius:'57%',indicator:pairs },
    series:[{ type:'radar',areaStyle:{opacity:.14}, data:[{value:pairs.map(p=>+p.value.toFixed(2))}] }] };
  if (scored.length) {
    charts['单题得分 · 题号 / 轮次'] = bar(scored.map(r=>r.position+'/'+r.repeat), scored.map(r=>r.score.total),'#4d6bfe',100);
    charts['分数分布 · 题数'] = bar(['<60','60–69','70–79','80–89','90–100'],
      [0,60,70,80,90].map((n,i,a)=>scored.filter(r=>r.score.total>=n && r.score.total<(a[i+1]||101)).length),'#15aa96');
  }
  const data = Object.entries(agents).filter(([,a])=>a.tokens).map(([key,a])=>({name:agentLabel(key),value:a.tokens}));
  if (data.length) charts['研究 Token 分布'] = {...theme,legend:{bottom:0,type:'scroll'},
    series:[{type:'pie',radius:['40%','64%'],center:['50%','44%'],data,label:{show:false}}]};
  return charts;
});
const checks = { matched:'模式', web:'联网', cited:'引用' };
</script>
<template>
  <article>
    <header>
      <div><h2>{{ run.name }}</h2>
        <small>{{ run.config.dataset }} · v{{ run.config.version }} · {{ labels[run.config.mode] }} · {{ accountTime(run.created_at) }}</small>
      </div>
      <div class="inline">
        <button v-if="active" :disabled="busy" @click="emit('control','cancel')">取消评测</button>
        <button v-if="run.stale && active || run.status==='interrupted' || !active && run.items.some(r=>r.status==='cancelled')"
          :disabled="busy" @click="emit('control','resume')">继续未完成题目</button>
        <button v-if="!active && failed" :disabled="busy" @click="emit('control','retry')">重试失败项</button>
        <template v-if="!active">
          <button @click="download(run.name,run)">导出 JSON</button>
          <button @click="download(run.name,reportCsv(run),true)">导出 CSV</button>
        </template>
      </div>
    </header>
    <progress :value="finished" :max="run.items.length"></progress>
    <div class="between"><b>{{ states[run.status] }}</b><span>已处理 {{ finished }} / {{ run.items.length }} · 历时 {{ elapsed }}</span></div>
    <small v-if="active && run.stale">暂未收到 Worker 心跳，请检查 Worker 是否运行。继续时会保留已完成题目。</small>
    <details><summary>实验配置与版本</summary><pre>{{ JSON.stringify(run.config,null,2) }}</pre></details>
  </article>
  <template v-if="!active">
    <div class="metric-grid"><article v-for="[k,v] in Object.entries(result.metrics).slice(0,4)" :key="k">
      <small>{{ k }}</small><strong>{{ v }}</strong>
    </article></div>
    <div class="plot-grid">
      <article v-for="(option,title) in charts" :key="title"><h3>{{ title }}</h3>
        <AnalysisChart :option="option" :aria-label="title"/></article>
    </div>
    <article>
      <h3>质量与执行指标</h3>
      <div class="metrics"><div v-for="(v,k) in result.metrics" :key="k"><small>{{ k }}</small><b>{{ v }}</b></div></div>
      <small>裁判仅参考最多 20 个来源的开头节选，不能替代完整事实核查。仅对已评分题求均分。研究成功按生成报告统计，耗时与平均消耗仅含成功研究。费用为已记录调用的估算，含重试。无适用样本显示 —。</small>
      <details><summary>各智能体资源消耗</summary>
        <div class="between" v-for="(a,key) in result.agents" :key="key"><b>{{ agentLabel(key) }}</b>
          <span>{{ tokens(a.tokens) }} Token · {{ money(a.cost) }} · {{ (a.ms/1000).toFixed(1) }} 秒</span></div>
      </details>
    </article>
  </template>
  <article>
    <h2>单题明细</h2>
    <details v-for="r in run.items" :key="r.id">
      <summary><span class="badge" :class="r.status">{{ states[r.status] }}</span>
        {{ r.position }}. {{ r.title || r.question.question }}
        <b v-if="run.config.repeats>1"> · 第 {{ r.repeat }} 轮</b>
        <b v-if="r.score"> · {{ r.score.total }} 分</b>
      </summary>
      <p v-if="r.error || r.data?.error" role="alert">{{ r.error || r.data.error }}</p>
      <button v-if="!active && ['failed','timeout'].includes(r.status)" :disabled="busy" @click="emit('control','retry',r.id)">重试本题</button>
      <p v-if="r.score">{{ r.score.summary }}</p>
      <template v-if="r.question">
        <p>参考要点 · {{ r.question.key_points.join('、') || '未设置' }}</p>
        <p v-if="r.question.answer">参考答案 · {{ r.question.answer }}</p>
        <p v-if="r.data.stats">{{ labels[r.data.mode] }} · {{ r.data.elapsed_s }} 秒 · {{ tokens(r.data.stats.total_tokens) }} Token · {{ money(r.data.stats.total_cost) }}</p>
        <p v-if="r.data.judge_usage?.tokens">裁判 · {{ r.data.judge_usage.tokens }} Token · {{ money(r.data.judge_usage.cost) }}</p>
        <div class="inline" v-if="r.score"><b v-for="(title,k) in dims" :key="k">{{ title }} {{ r.score[k] ?? '—' }}</b></div>
        <p v-if="r.data.citations">引用 {{ r.data.citations.unique_refs }} 个 · 无效编号 {{ r.data.citations.fabricated.join(', ') || '无' }}</p>
        <div v-if="r.data.checks" class="inline"><span v-for="(title,k) in checks" :key="k">{{ title }} {{ r.data.checks[k]==null ? '未限定' : r.data.checks[k] ? '通过' : '未通过' }}</span></div>
        <details v-if="r.data.report"><summary>研究报告</summary><MarkdownView :source="r.data.report"/></details>
        <details v-if="r.data.sources?.length"><summary>引用原文节选</summary><p v-for="s in r.data.sources" :key="s.citation_id">[{{ s.citation_id }}] {{ s.title }} · {{ s.url }}<br>{{ s.excerpt }}</p></details>
        <details v-if="r.data.trace?.length"><summary>Agent 调用记录</summary>
          <p v-for="t in r.data.trace" :key="t.id">{{ agentLabel(t.agent) }} · {{ t.name }} · {{ t.duration_ms }} ms · {{ t.total_tokens }} Token<br>{{ t.output_preview }}</p>
        </details>
      </template>
    </details>
  </article>
</template>
