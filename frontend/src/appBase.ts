const APP_BASE_ASSET_PLACEHOLDER = '/__APP_BASE__/'
const APP_BASE_PATH_CANDIDATES = ['/obsidian']

export function getRuntimeAppBasePath() {
  if (typeof window === 'undefined') {
    return ''
  }
  const { pathname } = window.location
  return APP_BASE_PATH_CANDIDATES.find((basePath) => (
    pathname === basePath || pathname.startsWith(`${basePath}/`)
  )) || ''
}

export function getAppBasePath() {
  const envBase = `${import.meta.env.BASE_URL ?? '/'}`.trim()
  if (envBase && envBase !== '/' && envBase !== APP_BASE_ASSET_PLACEHOLDER) {
    return envBase.replace(/\/+$/, '')
  }
  return getRuntimeAppBasePath()
}

export function getAppPathname() {
  if (typeof window === 'undefined') {
    return '/'
  }
  const basePath = getAppBasePath()
  const { pathname } = window.location
  if (!basePath) {
    return pathname
  }
  const appPathname = pathname.slice(basePath.length)
  return appPathname || '/'
}

export function withAppBasePath(path: string) {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  const basePath = getAppBasePath()
  if (!basePath) {
    return normalizedPath
  }
  return `${basePath}${normalizedPath}`
}
