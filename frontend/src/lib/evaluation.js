import Papa from 'papaparse';
import { money, percent, tokens } from './dashboard.js';

export const states = {
  queued: '排队中', pending: '等待中', running: '运行中', judging: '评分中', partial: '部分失败',
  interrupted: '已中断', cancelled: '已取消', done: '已完成', failed: '失败', timeout: '超时',
};
export const activeRun = run => ['running', 'queued'].includes(run?.status);
export const dims = { relevance: '相关性', accuracy: '准确性', completeness: '完整性', citation: '引用正确性', structure: '结构' };
export const emptyQuestion = () => ({
  question: '', type: 'research', difficulty: 'medium', key_points: [], answer: '', expected: '', web: false, citation: false,
});
export function parseQuestions(filename, text) {
  const csv = filename.toLowerCase().endsWith('.csv');
  const parsed = csv ? Papa.parse(text, { header: true, skipEmptyLines: 'greedy' }) : JSON.parse(text.replace(/^\uFEFF/, ''));
  if (csv && parsed.errors.length) throw Error('CSV 列数或引号不正确');
  const rows = csv ? parsed.data : parsed.questions || parsed;
  if (!Array.isArray(rows) || !rows.length) throw Error('请选择含有 question 字段的题目列表');
  return rows.map((r, i) => {
    if (!r?.question?.trim()) throw Error('第 ' + (i + 1) + ' 题缺少 question');
    const q = emptyQuestion();
    for (const k of Object.keys(q)) if (r[k] != null && r[k] !== '') q[k] = r[k];
    if (!Array.isArray(q.key_points)) q.key_points = String(q.key_points).split(/[|\n]/).filter(Boolean);
    for (const k of ['web','citation']) q[k] = /^(true|1|是)$/i.test(String(q[k]));
    return q;
  });
}

export function download(name, data, csv = false) {
  const body = csv ? '\uFEFF' + Papa.unparse(data, { escapeFormulae: true }) : JSON.stringify(data, null, 2);
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([body], { type: csv ? 'text/csv;charset=utf-8' : 'application/json' }));
  link.download = name + (csv ? '.csv' : '.json');
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

const sum = values => values.reduce((a,b) => a + Number(b || 0), 0);
const ratio = (n, d) => d ? n / d : null;
const avg = values => ratio(sum(values), values.length);
const decimal = n => n == null ? '—' : Number(n.toFixed(2)).toString();

export function summary(run) {
  const rows = run.items.filter(r => ['done','failed','timeout'].includes(r.status));
  const reports = rows.filter(r => r.data.report);
  const scored = rows.filter(r => r.score);
  const times = reports.map(r => r.data.elapsed_s).sort((a,b) => a-b);
  const quantile = p => times[Math.ceil(p * times.length)-1];
  const dimensions = Object.keys(dims).map(k => avg(scored.map(r => r.score[k]).filter(n => n != null)));
  const checks = rows.map(r => r.data.checks).filter(Boolean);
  const passing = k => percent(avg(checks.map(c => c[k]).filter(v => v != null)));
  const toolCount = sum(checks.map(c => c.tools));
  const refs = sum(reports.map(r => r.data.citations?.unique_refs));
  const invalid = sum(reports.map(r => r.data.citations?.fabricated.length));
  const attempts = run.items.flatMap(r => [...(r.previous || []).map(a => a.data), r.data]);
  const tasks = [...new Map(attempts.filter(d => d.stats).map(d => [d.task_id, d.stats])).values()];
  const expense = sum(tasks.map(t => t.total_cost));
  const grading = sum(attempts.map(d => d.judge_usage?.cost));
  const mean = key => reports.length ? tokens(Math.round(avg(reports.map(r => r.data.stats[key])))) : '—';
  const metrics = {
    '综合评分': decimal(avg(scored.map(r => r.score.total))),
    '研究成功率': percent(ratio(reports.length, rows.length)),
    '平均耗时（秒）': decimal(avg(times)), '累计费用': money(expense + grading),
    '已评分': scored.length + ' / ' + run.items.length,
    '模式命中率': passing('matched'), '联网达标率': passing('web'), '引用达标率': passing('cited'),
    '引用有效率': percent(ratio(refs-invalid,refs)), '无效引用率': percent(ratio(invalid,refs)),
    '工具成功率': percent(ratio(sum(checks.map(c => c.tools_ok)), toolCount)),
    '研究超时率': percent(ratio(rows.filter(r => r.status === 'timeout').length, rows.length)),
    'P50 耗时（秒）': decimal(quantile(.5)), 'P95 耗时（秒）': decimal(quantile(.95)),
    '平均输入 Token': mean('prompt_tokens'), '平均输出 Token': mean('completion_tokens'),
    '平均总 Token': mean('total_tokens'),
    '平均研究费用': reports.length ? money(avg(reports.map(r => r.data.stats.total_cost))) : '—',
    '研究费用': money(expense), '裁判费用': money(grading),
    '研究 Token': tokens(sum(tasks.map(t => t.total_tokens))),
    '裁判 Token': tokens(sum(attempts.map(d => d.judge_usage?.tokens))),
  };
  const agents = {};
  for (const task of tasks) for (const [key,v] of Object.entries(task.by_agent)) {
    const a = agents[key] ??= { tokens: 0, cost: 0, ms: 0 };
    a.tokens += v.tokens; a.cost += v.cost; a.ms += v.duration_ms;
  }
  return { metrics, dimensions, agents, scored };
}

export function reportCsv(run) {
  return run.items.map(r => ({
    run: run.name, dataset: run.config.dataset, version: run.config.version, mode: run.config.mode,
    position: r.position, repeat: r.repeat, question: r.question.question, status: r.status,
    actual_mode: r.data.mode, seconds: r.data.elapsed_s, tokens: r.data.stats?.total_tokens,
    cost: r.data.stats?.total_cost, judge_cost: r.data.judge_usage?.cost, judge_tokens: r.data.judge_usage?.tokens,
    invalid_refs: r.data.citations?.fabricated.join('|'), ...r.data.checks,
    ...Object.fromEntries([...Object.keys(dims),'total','summary'].map(k => [k,r.score?.[k]])),
    error: r.data.error, report: r.data.report,
  }));
}
