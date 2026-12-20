let localToken = ''
let bootstrapPromise: Promise<Record<string, unknown>> | null = null

export async function bootstrap(): Promise<Record<string, unknown>> {
  if (!bootstrapPromise) {
    bootstrapPromise = fetch('/api/bootstrap', { cache: 'no-store' }).then(async (response) => {
      if (!response.ok) throw new Error('无法取得本地会话令牌')
      const data = await response.json()
      localToken = data.token
      return data
    }).finally(() => { bootstrapPromise = null })
  }
  return bootstrapPromise
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    ...options,
    headers: {
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...(options.headers ?? {}),
      'X-Scope-Token': localToken,
    },
    cache: 'no-store',
  })
  if (!response.ok) {
    let message = `请求失败（HTTP ${response.status}）`
    try {
      const body = await response.json()
      const detail = body.detail
      if (typeof detail === 'string') message = detail
      else if (detail?.message) message = detail.message
    } catch {
      // Keep the status-based fallback.
    }
    throw new Error(message)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export function wsUrl(): string {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}/ws?token=${encodeURIComponent(localToken)}`
}

export async function downloadExport(path: string, suggestedName: string): Promise<void> {
  const response = await fetch(path, { headers: { 'X-Scope-Token': localToken }, cache: 'no-store' })
  if (!response.ok) throw new Error(`导出失败（HTTP ${response.status}）`)
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = suggestedName
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

