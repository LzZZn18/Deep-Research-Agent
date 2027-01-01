// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { createApp, nextTick } from 'vue';
import { createRouter, createMemoryHistory } from 'vue-router';
import Evaluation from '../src/views/Evaluation.vue';
import { summary, reportCsv, parseQuestions } from '../src/lib/evaluation.js';
import { request } from '../src/lib/api.js';

vi.mock('../src/lib/api.js', () => ({ request:vi.fn() }));
vi.mock('../src/lib/sse.js', () => ({ subscribeEvents:vi.fn() }));
let app;
afterEach(()=>{
  app?.unmount();
  document.body.innerHTML='';
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
const question = { question:'A, B?', key_points:['a','b'], expected:'research' };
const stats = { prompt_tokens:6,completion_tokens:4,total_tokens:10,total_cost:.2,by_agent:{writer:{tokens:10,cost:.2,duration_ms:200}} };
const data = { task_id:1,report:'demo',elapsed_s:2,checks:{tools:0,tools_ok:0,matched:false},
  stats,citations:{unique_refs:0,fabricated:[]},judge_usage:{tokens:3,cost:.1} };
const run = { name:'Test',created_at:'2026-01-01',updated_at:'2026-01-02',id:1,status:'done',config:{mode:'quick',dataset:'sample',dataset_id:1,version:1,repeats:1},
  items:[{id:1,position:1,repeat:1,status:'done',data,question,previous:[{data}],score:{
    relevance:4,accuracy:4,structure:4,completeness:4,total:80,summary:'ok',
  }}]};
it('CSV 支持逗号、换行和布尔字段，并保留无评分题',()=>{
  const rows=parseQuestions('file.csv','question,key_points,web,citation\n"A, B?","a\nb",true,false');
  expect(rows[0]).toMatchObject({question:'A, B?',key_points:['a','b'],web:true,citation:false});
  expect(reportCsv(run)[0].total).toBe(80);
  expect(parseQuestions('file.json',JSON.stringify(rows))).toEqual(rows);
});
it('评分重试保留裁判费用，研究只统计一次，无引用时不虚报有效率',()=>{
  const {metrics}=summary(run);
  expect(metrics['累计费用']).toBe('¥0.40');
  expect(metrics['研究 Token']).toBe('10');
  expect(metrics['裁判 Token']).toBe('6');
  expect(metrics['引用有效率']).toBe('—');
  expect(metrics['模式命中率']).toBe('0.00%');
});
it('从概览进入报告，渲染四张图并对比实验', async()=>{
  vi.stubGlobal('ResizeObserver',class { observe(){} disconnect(){} });
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue({measureText:s=>({width:String(s).length*8})});
  vi.spyOn(HTMLElement.prototype,'clientWidth','get').mockReturnValue(440);
  vi.spyOn(HTMLElement.prototype,'clientHeight','get').mockReturnValue(256);
  const router=createRouter({history:createMemoryHistory(),routes:[{path:'/evaluations',component:Evaluation}]});
  await router.push('/evaluations');
  const other={...run,id:2,name:'other'};
  request.mockImplementation(async url=>url.endsWith('/1')?run:url.endsWith('/2')?other:
    {datasets:[{id:1,name:'sample',version:1,questions:[question]}],runs:[run,other]});
  app=createApp(Evaluation).use(router);
  app.mount(document.body);
  await vi.waitFor(()=>expect(document.querySelectorAll('.row').length).toBe(2));
  document.querySelector('.row').click();
  await vi.waitFor(()=>expect(document.querySelectorAll('.plot svg')).toHaveLength(4));
  await router.push('/evaluations?tab=compare');
  await nextTick();
  for (const el of document.querySelectorAll('.run-choice input')) {
    el.click();
    await nextTick();
  }
  expect(document.querySelector('article .primary').disabled).toBe(false);
  await nextTick();
  document.querySelector('article .primary').click();
  await vi.waitFor(()=>expect(document.querySelector('table').textContent).toContain('模式命中率'));
});
