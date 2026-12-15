import { resolveApiUrl } from '../../publicPath'

type ApiResult = {
  code: number
  data?: Record<string, unknown>
  message?: string
}

let getServiceAuthToken = async () => ''

export function configureAuthRequest(getServiceToken: () => Promise<string>) {
  getServiceAuthToken = getServiceToken
}

function isLoginRequest(url: string) {
  return url === '/login' || url.startsWith('/login/')
}

function parseJsonBody(body: BodyInit | null | undefined) {
  if (typeof body !== 'string' || !body.trim()) {
    return {}
  }
  try {
    const data = JSON.parse(body) as unknown
    return data && typeof data === 'object' && !Array.isArray(data) ? data as Record<string, unknown> : {}
  } catch {
    return {}
  }
}

function buildOptionsWithAuthBody(options: RequestInit, token: string) {
  const method = `${options.method ?? 'GET'}`.toUpperCase()
  if (!token || method === 'GET' || method === 'HEAD') {
    return options
  }
  const body = parseJsonBody(options.body)
  return {
    ...options,
    body: JSON.stringify({ ...body, authToken: token }),
  }
}

export async function requestJsonWithAuth(url: string, options: RequestInit = {}, authToken = '') {
  const token = authToken || (isLoginRequest(url) ? '' : await getServiceAuthToken())
  const optionsWithAuthBody = buildOptionsWithAuthBody(options, token)
  const headers = new Headers(optionsWithAuthBody.headers || {})
  if (!headers.has('Content-Type') && optionsWithAuthBody.body) {
    headers.set('Content-Type', 'application/json')
  }
  const response = await fetch(resolveApiUrl(url), {
    credentials: 'include',
    ...optionsWithAuthBody,
    headers,
  })
  let body: ApiResult = { code: -1 }
  try {
    body = (await response.json()) as ApiResult
  } catch {
    body = { code: -1, message: 'invalid json response' }
  }
  return {
    status: response.status,
    code: Number.isFinite(Number(body.code)) ? Number(body.code) : -1,
    data: body.data ?? {},
    message: `${body.message ?? ''}`.trim(),
  }
}

export async function requestBlobWithAuth(url: string, options: RequestInit = {}, authToken = '') {
  const token = authToken || (isLoginRequest(url) ? '' : await getServiceAuthToken())
  const optionsWithAuthBody = buildOptionsWithAuthBody(options, token)
  const headers = new Headers(optionsWithAuthBody.headers || {})
  if (!headers.has('Content-Type') && optionsWithAuthBody.body) {
    headers.set('Content-Type', 'application/json')
  }
  const response = await fetch(resolveApiUrl(url), {
    credentials: 'include',
    ...optionsWithAuthBody,
    headers,
  })
  if (!response.ok) {
    let messageText = `request failed: ${response.status}`
    try {
      const result = await response.json() as ApiResult
      messageText = `${result.message || messageText}`
    } catch {
      messageText = `request failed: ${response.status}`
    }
    throw new Error(messageText)
  }
  return response.blob()
}
