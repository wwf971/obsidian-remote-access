/// <reference types="vite/client" />

import { getRuntimeAppBasePath } from './src/appBase'

export function resolveBackendBaseUrl() {
  const envBase = `${import.meta.env.VITE_BACKEND_BASE_URL ?? ''}`.trim()
  if (envBase) {
    return envBase.replace(/\/+$/, '')
  }
  return getRuntimeAppBasePath()
}

export function resolveApiUrl(pathValue: string) {
  const pathText = pathValue.startsWith('/') ? pathValue : `/${pathValue}`
  const baseUrl = resolveBackendBaseUrl()
  return baseUrl ? `${baseUrl}${pathText}` : pathText
}

export function resolveWebSocketUrl(pathValue: string) {
  const pathText = pathValue.startsWith('/') ? pathValue : `/${pathValue}`
  const baseUrl = resolveBackendBaseUrl()
  if (baseUrl) {
    const url = new URL(baseUrl, window.location.origin)
    const wsProtocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
    return `${wsProtocol}//${url.host}${url.pathname.replace(/\/+$/, '')}${pathText}`
  }
  const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${wsProtocol}//${window.location.host}${pathText}`
}
