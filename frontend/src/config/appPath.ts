export const APP_PATH = {
  TEST: '/test/',
  MAIN: '/main/',
} as const

export type AppPathValue = typeof APP_PATH[keyof typeof APP_PATH]
