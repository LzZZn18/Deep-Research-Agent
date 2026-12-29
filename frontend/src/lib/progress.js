export function isActive(status) {
  return status === 'running' || status === 'pending';
}

function researchers(plan, status) {
  return (plan?.sub_questions || []).map((sub_question, index) => ({ index, sub_question, status }));
}

export function snapshot(task) {
  const step = task.status === 'done' ? 5 : ({ planned: 1, researched: 2, writing: 3 }[task.stage] || 0);
  const plan = task.plan?.complexity || task.plan?.sub_questions ? task.plan : null;
  return {
    step, plan,
    researchers: researchers(plan, step >= 2 ? 'done' : isActive(task.status) ? 'pending' : 'stopped'),
    criticRounds: task.critic_rounds || [],
    toolLogs: (task.trace || []).filter(t => t.kind === 'tool')
      .map(t => `▸ ${t.name}(${t.input_preview || ''})\n  ${t.output_preview || ''}`),
    stats: task.stats,
    report: task.status === 'done' ? task.report : '',
    notice: '',
  };
}

function addTrace(stats, data) {
  const agent = stats.by_agent[data.agent] ??= { tokens: 0, cost: 0, duration_ms: 0, calls: 0 };
  stats.prompt_tokens += data.prompt_tokens || 0;
  stats.completion_tokens += data.completion_tokens || 0;
  stats.total_tokens += data.total_tokens || 0;
  stats.total_cost += data.cost || 0;
  stats.total_duration_ms += data.duration_ms || 0;
  stats.calls++;
  agent.tokens += data.total_tokens || 0;
  agent.cost += data.cost || 0;
  agent.duration_ms += data.duration_ms || 0;
  agent.calls++;
}

export function applyEvent(progress, event, data) {
  switch (event) {
    case 'plan':
      progress.plan = data;
      progress.step = 1;
      progress.researchers = researchers(data, 'pending');
      progress.notice = '';
      break;
    case 'researcher_start':
    case 'researcher_done': {
      const person = progress.researchers[data.index];
      if (person) person.status = event === 'researcher_start' ? 'running' : 'done';
      if (progress.researchers.every(r => r.status === 'done')) progress.step = 2;
      break;
    }
    case 'critic_start': progress.step = 3; break;
    case 'critic_result':
      progress.criticRounds = progress.criticRounds.filter(c => c.round !== data.round);
      progress.criticRounds.push(data);
      break;
    case 'writer_rewrite': progress.step = 2; break;
    case 'tool_call': progress.toolLogs.push(`▸ ${data.tool}(${JSON.stringify(data.arguments)})`); break;
    case 'tool_result': progress.toolLogs.push('  ' + (data.result_preview || '')); break;
    case 'trace': addTrace(progress.stats, data); break;
    case 'notice': progress.notice = data.message; break;
    case 'answer_start': progress.report = ''; break;
    case 'answer': progress.report = data.content; break;
  }
}
