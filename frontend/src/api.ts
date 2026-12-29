export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message) }
  /** 请求可能已到达服务器，但结果未知 */
  get uncertain() { return this.code === 'timeout' || this.code === 'network' || this.code === 'submit_unknown' }
}

interface Options { body?: unknown; form?: FormData; timeout?: number }

async function request<T>(method: string, path: string, { body, form, timeout = 60_000 }: Options = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: form ?? (body === undefined ? undefined : JSON.stringify(body)),
      signal: AbortSignal.timeout(timeout),
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'TimeoutError') throw new ApiError(0, 'timeout', '等待服务器响应超时。')
    throw new ApiError(0, 'network', '无法连接服务器，请检查服务是否已启动。')
  }
  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(response.status, data?.code ?? 'http', data?.message ?? `请求失败（HTTP ${response.status}）。`)
  return data as T
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body: unknown = {}, timeout?: number) => request<T>('POST', path, { body, timeout }),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, { body }),
  patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, { body }),
  upload: <T>(path: string, form: FormData) => request<T>('POST', path, { form }),
}

export const messageOf = (error: unknown) => (error instanceof Error ? error.message : '操作没有成功，请重试。')
