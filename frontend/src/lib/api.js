export async function request(path, init) {
  const response = await fetch('/api' + path, init);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : 'HTTP ' + response.status);
  }
  if (data == null) throw new Error('服务返回了无效数据');
  return data;
}

export function createResearch(question) {
  return request('/research', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }),
  });
}
