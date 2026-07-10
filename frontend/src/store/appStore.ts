import { makeAutoObservable, runInAction } from 'mobx'
import { createAuthStore } from '@wwf971/react-comp-misc'
import { configureAuthRequest, requestJsonWithAuth } from '../auth/requestAuth'

async function requestJsonData(url: string, options: RequestInit = {}) {
  const result = await requestJsonWithAuth(url, options)
  if (result.code !== 0) {
    throw new Error(result.message || `request failed: ${result.status}`)
  }
  return result.data || {}
}

export const authStore = createAuthStore({
  storageKey: 'obsidian-access-smb-auth-token',
  autoLoginStorageKey: 'obsidian-access-smb-auto-login-enabled',
  requestJsonData,
  loginSuccessMessage: 'login ok',
  logoutSuccessMessage: 'logged out',
})

configureAuthRequest(authStore.getServiceToken)

class UiStore {
  testItemKeySelected = '1a-service-endpoints'

  constructor() {
    makeAutoObservable(this, {}, { autoBind: true })
  }

  setTestItemKeySelected(testItemKey: string) {
    this.testItemKeySelected = `${testItemKey ?? ''}`.trim() || this.testItemKeySelected
  }
}

class AppStore {
  isBootstrapping = false
  bootstrapMessage = ''

  constructor() {
    makeAutoObservable(this, {}, { autoBind: true })
  }

  async bootstrap() {
    if (!authStore.isLoggedIn) return
    if (this.isBootstrapping) return
    runInAction(() => {
      this.isBootstrapping = true
      this.bootstrapMessage = ''
    })
    try {
      await Promise.resolve()
    } catch (error) {
      runInAction(() => {
        this.bootstrapMessage = error instanceof Error ? error.message : 'bootstrap failed'
      })
    } finally {
      runInAction(() => {
        this.isBootstrapping = false
      })
    }
  }
}

export const uiStore = new UiStore()
export const appStore = new AppStore()
