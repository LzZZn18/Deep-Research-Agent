export async function readResponse(response) {
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message = typeof data?.detail === 'string' ? data.detail : 'HTTP ' + response.status;
    throw Object.assign(new Error(message), { status: response.status });
  }
  if (data == null) throw new Error('服务返回了无效数据');
  return data;
}

export function jsonBody(data, method = 'POST') {
  return {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'DeepResearch' },
    body: JSON.stringify(data),
  };
}
