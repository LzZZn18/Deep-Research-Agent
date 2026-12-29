export function fmtElapsed(s) {
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}m ${r}s`;
}

export function taskStatusText(s) {
  return s === 'done' ? '完成'
    : s === 'failed' ? '失败'
    : s === 'cancelled' ? '已取消'
    : s === 'pending' ? '排队中'
    : '进行中';
}

export function fmtDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  const pad = (n) => String(n).padStart(2, '0');
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function agentLabel(a) {
  if (a === 'planner') return '规划';
  if (a === 'writer') return '撰写';
  if (a === 'critic') return '审核';
  const m = /^researcher-(\d+)$/.exec(a);
  if (m) return `研究员 ${m[1]}`;
  return a;
}

const beijingTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

export function accountTime(value) {
  return value ? beijingTime.format(new Date(value)) : '暂无记录';
}
