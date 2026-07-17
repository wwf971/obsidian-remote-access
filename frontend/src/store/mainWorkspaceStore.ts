import { makeAutoObservable, runInAction } from 'mobx'
import { mainTabStore } from './mainTabStore'
import { normalizeVaultPath, sideBarTreeStore } from './sideBarTreeStore'
import { vaultStore } from './vaultStore'

export type MainWorkspaceMessageStatus = 'idle' | 'loading' | 'success' | 'error' | 'info'

class MainWorkspaceStore {
  isInitialized = false
  isInitializing = false
  focusRequestSeq = 0
  messageStatus: MainWorkspaceMessageStatus = 'idle'
  messageText = ''
  messageScrollLeft = 0

  constructor() {
    makeAutoObservable(this, {}, { autoBind: true })
  }

  setMessage(messageStatus: MainWorkspaceMessageStatus, messageText: string) {
    this.messageStatus = messageStatus
    this.messageText = `${messageText || ''}`
    this.messageScrollLeft = 0
  }

  dismissMessage() {
    this.messageStatus = 'idle'
    this.messageText = ''
    this.messageScrollLeft = 0
  }

  setMessageScrollLeft(messageScrollLeft: number) {
    this.messageScrollLeft = Math.max(0, Number(messageScrollLeft || 0))
  }

  async requestInitialize() {
    if (this.isInitialized || this.isInitializing) return
    runInAction(() => {
      this.isInitializing = true
      this.setMessage('loading', 'loading vault tree')
    })
    try {
      const result = await vaultStore.requestLoadObsidianAccessPoints('main')
      if (!result.isSuccess) {
        throw new Error(result.messageText || 'vault load failed')
      }
      runInAction(() => {
        sideBarTreeStore.ensureVaultRoots(vaultStore.obsidianAccessPointItems)
      })
      const results = await Promise.all(sideBarTreeStore.itemRootPseudoIds.map((itemPseudoId) => (
        sideBarTreeStore.requestLoadChildren(itemPseudoId)
      )))
      const countFailed = results.filter((item) => !item.isSuccess).length
      runInAction(() => {
        this.isInitialized = true
        this.setMessage(
          countFailed > 0 ? 'error' : 'success',
          countFailed > 0
            ? `${countFailed} vault root folder(s) failed to load`
            : `${sideBarTreeStore.itemRootPseudoIds.length} vault(s) loaded`,
        )
      })
    } catch (error) {
      runInAction(() => {
        this.setMessage('error', error instanceof Error ? error.message : 'workspace initialize failed')
      })
    } finally {
      runInAction(() => {
        this.isInitializing = false
      })
    }
  }

  async handleTreeEvent(eventType: string, eventData?: Record<string, any>) {
    const itemPseudoId = `${eventData?.itemId ?? ''}`
    const item = sideBarTreeStore.getItem(itemPseudoId)
    if (!item) return { code: -1, message: 'tree item not found' }
    if (eventType === 'toggleExpand') {
      const isExpanded = eventData?.nextIsExpanded === true
      sideBarTreeStore.setItemExpanded(itemPseudoId, isExpanded)
      if (isExpanded) {
        const result = await sideBarTreeStore.requestLoadChildren(itemPseudoId)
        if (!result.isSuccess && result.messageText !== 'folder is loading') {
          this.setMessage('error', result.messageText)
          return { code: -1, message: result.messageText }
        }
      }
      return { code: 0 }
    }
    if (eventType === 'reloadChildren') {
      const result = await sideBarTreeStore.requestLoadChildren(itemPseudoId, { isForceReload: true })
      if (!result.isSuccess) {
        this.setMessage('error', result.messageText)
        return { code: -1, message: result.messageText }
      }
      return { code: 0 }
    }
    if (eventType === 'itemClick') {
      sideBarTreeStore.setItemSelected(itemPseudoId)
      if (item.isDir) return { code: 0 }
      const result = mainTabStore.openTreeItem(item)
      if (!result.isSuccess) {
        this.setMessage('error', `${item.name}: ${result.messageText}`)
        return { code: -1, message: result.messageText }
      }
      if (result.isCreated) {
        const loadResult = await mainTabStore.requestLoadContent(result.tabPseudoId)
        this.setMessage(loadResult.isSuccess ? 'success' : 'error', loadResult.isSuccess ? `opened ${item.path}` : loadResult.messageText)
      } else {
        const tab = mainTabStore.tabItemsByPseudoId[result.tabPseudoId]
        if (tab?.messageStatus === 'error') {
          const loadResult = await mainTabStore.requestLoadContent(result.tabPseudoId)
          this.setMessage(loadResult.isSuccess ? 'success' : 'error', loadResult.isSuccess ? `opened ${item.path}` : loadResult.messageText)
        } else {
          this.setMessage('info', `focused ${item.path}`)
        }
      }
      return { code: 0 }
    }
    return { code: 0 }
  }

  async sideBarFocusToDir(config: { vaultId: string, path: string, isSelectAlso?: boolean }) {
    const vaultId = `${config.vaultId || ''}`.trim()
    const path = normalizeVaultPath(config.path, true)
    const requestSeq = this.focusRequestSeq + 1
    this.focusRequestSeq = requestSeq
    const rootItem = sideBarTreeStore.getItemByPath(vaultId, '/', true)
    if (!rootItem) {
      const messageText = 'vault root is not loaded'
      this.setMessage('error', messageText)
      return { isSuccess: false, itemPseudoId: '', messageText }
    }

    let itemCurrent = rootItem
    const segments = path.split('/').filter(Boolean)
    for (let index = 0; index < segments.length; index += 1) {
      if (this.focusRequestSeq !== requestSeq) {
        return { isSuccess: false, itemPseudoId: '', messageText: 'focus request replaced' }
      }
      sideBarTreeStore.setItemExpanded(itemCurrent.itemPseudoId, true)
      const result = await sideBarTreeStore.requestLoadChildren(itemCurrent.itemPseudoId)
      if (!result.isSuccess && result.messageText !== 'folder is loading') {
        this.setMessage('error', result.messageText)
        return { isSuccess: false, itemPseudoId: '', messageText: result.messageText }
      }
      const pathCurrent = normalizeVaultPath(`/${segments.slice(0, index + 1).join('/')}`, true)
      const itemNext = sideBarTreeStore.getItemByPath(vaultId, pathCurrent, true)
      if (!itemNext) {
        const messageText = `folder not found: ${pathCurrent}`
        this.setMessage('error', messageText)
        return { isSuccess: false, itemPseudoId: '', messageText }
      }
      itemCurrent = itemNext
    }

    runInAction(() => {
      sideBarTreeStore.setItemFocused(itemCurrent.itemPseudoId)
      sideBarTreeStore.setItemReveal(itemCurrent.itemPseudoId)
      if (config.isSelectAlso === true) {
        sideBarTreeStore.setItemSelected(itemCurrent.itemPseudoId)
      }
      this.setMessage('info', `focused ${itemCurrent.path}`)
    })
    return { isSuccess: true, itemPseudoId: itemCurrent.itemPseudoId, messageText: '' }
  }

  async requestRenameTabFile(tabPseudoId: string, nameNext: string) {
    const tab = mainTabStore.tabItemsByPseudoId[tabPseudoId]
    if (!tab) {
      return { isSuccess: false, messageText: 'tab not found' }
    }
    const result = await mainTabStore.requestRenameFile(tabPseudoId, nameNext)
    if (!result.isSuccess) {
      this.setMessage('error', result.messageText)
      return { isSuccess: false, messageText: result.messageText }
    }
    const data = result.data as Record<string, any> | null
    if (data) {
      sideBarTreeStore.updateFilePath(tab.treeItemPseudoId, `${data.pathNext ?? tab.path}`, data.sqlData || null)
    }
    this.setMessage('success', result.messageText || `renamed ${tab.path}`)
    return { isSuccess: true, messageText: result.messageText }
  }
}

export const mainWorkspaceStore = new MainWorkspaceStore()
