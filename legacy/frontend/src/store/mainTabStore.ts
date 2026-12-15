import { makeAutoObservable, runInAction } from 'mobx'
import { isSmbImageFileName } from '@wwf971/file-access-smb'
import { requestBlobWithAuth, requestJsonWithAuth } from '../auth/requestAuth'
import { createPseudoId, normalizeVaultPath, type SideBarTreeItem } from './sideBarTreeStore'

export type MainTabKind = 'markdown' | 'image'
export type MainTabMessageStatus = 'idle' | 'loading' | 'success' | 'error'

export type MainTabItem = {
  tabPseudoId: string
  treeItemPseudoId: string
  vaultId: string
  objId: string
  path: string
  name: string
  tabKind: MainTabKind
  contentText: string
  imageUrl: string
  isContentLoading: boolean
  contentRequestSeq: number
  messageStatus: MainTabMessageStatus
  messageText: string
  isPathEditing: boolean
  isRenaming: boolean
  renameErrorText: string
  bodyScrollTop: number
}

function getPathKey(vaultId: string, path: string) {
  return `${vaultId}\n${path}`
}

function getTabKind(item: SideBarTreeItem): MainTabKind | null {
  const isNote = item.sqlData?.isNote === true
  if (isNote || /\.(md|markdown)$/i.test(item.name)) return 'markdown'
  if (isSmbImageFileName(item.name)) return 'image'
  return null
}

export class MainTabStore {
  tabPseudoIds: string[] = []
  tabItemsByPseudoId: Record<string, MainTabItem> = {}
  tabPseudoIdByPathKey: Record<string, string> = {}
  tabPseudoIdActive = ''

  constructor() {
    makeAutoObservable(this, {}, { autoBind: true })
  }

  get tabItems() {
    return this.tabPseudoIds.map((tabPseudoId) => this.tabItemsByPseudoId[tabPseudoId]).filter(Boolean)
  }

  setTabActive(tabPseudoId: string) {
    if (this.tabItemsByPseudoId[tabPseudoId]) {
      this.tabPseudoIdActive = tabPseudoId
    }
  }

  openTreeItem(item: SideBarTreeItem) {
    const tabKind = getTabKind(item)
    if (!tabKind) {
      return { isSuccess: false, tabPseudoId: '', isCreated: false, messageText: 'file type is not supported for preview' }
    }
    const path = normalizeVaultPath(item.path, false)
    const pathKey = getPathKey(item.vaultId, path)
    const tabPseudoIdExisting = this.tabPseudoIdByPathKey[pathKey] || ''
    if (tabPseudoIdExisting && this.tabItemsByPseudoId[tabPseudoIdExisting]) {
      this.tabPseudoIdActive = tabPseudoIdExisting
      return { isSuccess: true, tabPseudoId: tabPseudoIdExisting, isCreated: false, messageText: '' }
    }
    const tabPseudoId = createPseudoId()
    const objId = `${item.sqlData?.objId ?? ''}`
    this.tabItemsByPseudoId[tabPseudoId] = {
      tabPseudoId,
      treeItemPseudoId: item.itemPseudoId,
      vaultId: item.vaultId,
      objId,
      path,
      name: item.name,
      tabKind,
      contentText: '',
      imageUrl: '',
      isContentLoading: false,
      contentRequestSeq: 0,
      messageStatus: 'idle',
      messageText: '',
      isPathEditing: false,
      isRenaming: false,
      renameErrorText: '',
      bodyScrollTop: 0,
    }
    this.tabPseudoIds.push(tabPseudoId)
    this.tabPseudoIdByPathKey[pathKey] = tabPseudoId
    this.tabPseudoIdActive = tabPseudoId
    return { isSuccess: true, tabPseudoId, isCreated: true, messageText: '' }
  }

  reorderTabs(tabPseudoIdsNext: string[]) {
    const idSet = new Set(this.tabPseudoIds)
    const ids = tabPseudoIdsNext.filter((tabPseudoId) => idSet.has(tabPseudoId))
    if (ids.length === this.tabPseudoIds.length) {
      this.tabPseudoIds = ids
    }
  }

  closeTab(tabPseudoId: string) {
    const tab = this.tabItemsByPseudoId[tabPseudoId]
    if (!tab || tab.isRenaming) return
    const index = this.tabPseudoIds.indexOf(tabPseudoId)
    tab.contentRequestSeq += 1
    if (tab.imageUrl) {
      URL.revokeObjectURL(tab.imageUrl)
    }
    delete this.tabPseudoIdByPathKey[getPathKey(tab.vaultId, tab.path)]
    delete this.tabItemsByPseudoId[tabPseudoId]
    this.tabPseudoIds = this.tabPseudoIds.filter((id) => id !== tabPseudoId)
    if (this.tabPseudoIdActive === tabPseudoId) {
      this.tabPseudoIdActive = this.tabPseudoIds[Math.min(index, this.tabPseudoIds.length - 1)] || ''
    }
  }

  beginPathEdit(tabPseudoId: string) {
    const tab = this.tabItemsByPseudoId[tabPseudoId]
    if (tab && !tab.isRenaming) {
      tab.isPathEditing = true
      tab.renameErrorText = ''
    }
  }

  cancelPathEdit(tabPseudoId: string) {
    const tab = this.tabItemsByPseudoId[tabPseudoId]
    if (tab && !tab.isRenaming) {
      tab.isPathEditing = false
      tab.renameErrorText = ''
    }
  }

  dismissTabMessage(tabPseudoId: string) {
    const tab = this.tabItemsByPseudoId[tabPseudoId]
    if (tab) {
      tab.messageStatus = 'idle'
      tab.messageText = ''
    }
  }

  setBodyScrollTop(tabPseudoId: string, bodyScrollTop: number) {
    const tab = this.tabItemsByPseudoId[tabPseudoId]
    if (tab) {
      tab.bodyScrollTop = Math.max(0, Number(bodyScrollTop || 0))
    }
  }

  async requestLoadContent(tabPseudoId: string) {
    const tab = this.tabItemsByPseudoId[tabPseudoId]
    if (!tab || tab.isContentLoading) {
      return { isSuccess: false, messageText: tab ? 'file is loading' : 'tab not found' }
    }
    const requestSeq = tab.contentRequestSeq + 1
    runInAction(() => {
      tab.contentRequestSeq = requestSeq
      tab.isContentLoading = true
      tab.messageStatus = 'loading'
      tab.messageText = `loading ${tab.path}`
    })
    try {
      if (tab.tabKind === 'markdown') {
        const result = await requestJsonWithAuth('/vault/file/text', {
          method: 'POST',
          body: JSON.stringify({ vaultId: tab.vaultId, path: tab.path }),
        })
        if (result.code !== 0) {
          throw new Error(result.message || 'file load failed')
        }
        runInAction(() => {
          if (tab.contentRequestSeq !== requestSeq || this.tabItemsByPseudoId[tabPseudoId] !== tab) return
          tab.contentText = `${result.data?.contentText ?? ''}`
          tab.messageStatus = 'success'
          tab.messageText = result.data?.isDecodeLossy === true ? 'loaded with utf-8 replacement' : 'loaded'
        })
      } else {
        const blob = await requestBlobWithAuth('/vault/file/bytes', {
          method: 'POST',
          body: JSON.stringify({ vaultId: tab.vaultId, path: tab.path }),
        })
        const imageUrl = URL.createObjectURL(blob)
        runInAction(() => {
          if (tab.contentRequestSeq !== requestSeq || this.tabItemsByPseudoId[tabPseudoId] !== tab) {
            URL.revokeObjectURL(imageUrl)
            return
          }
          if (tab.imageUrl) {
            URL.revokeObjectURL(tab.imageUrl)
          }
          tab.imageUrl = imageUrl
          tab.messageStatus = 'success'
          tab.messageText = 'loaded'
        })
      }
      return { isSuccess: true, messageText: 'loaded' }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'file load failed'
      runInAction(() => {
        if (tab.contentRequestSeq !== requestSeq || this.tabItemsByPseudoId[tabPseudoId] !== tab) return
        tab.messageStatus = 'error'
        tab.messageText = messageText
      })
      return { isSuccess: false, messageText }
    } finally {
      runInAction(() => {
        if (tab.contentRequestSeq === requestSeq && this.tabItemsByPseudoId[tabPseudoId] === tab) {
          tab.isContentLoading = false
        }
      })
    }
  }

  async requestRenameFile(tabPseudoId: string, nameNext: string) {
    const tab = this.tabItemsByPseudoId[tabPseudoId]
    const nameNextText = `${nameNext || ''}`.trim()
    if (!tab || tab.isRenaming) {
      return { isSuccess: false, messageText: tab ? 'rename is running' : 'tab not found', data: null }
    }
    if (!nameNextText || nameNextText.includes('/') || nameNextText.includes('\\')) {
      return { isSuccess: false, messageText: 'file name is invalid', data: null }
    }
    if (nameNextText === tab.name) {
      tab.isPathEditing = false
      return { isSuccess: true, messageText: '', data: null }
    }
    runInAction(() => {
      tab.isRenaming = true
      tab.renameErrorText = ''
      tab.messageStatus = 'loading'
      tab.messageText = `renaming ${tab.name}`
    })
    try {
      const result = await requestJsonWithAuth('/obj/rename', {
        method: 'POST',
        body: JSON.stringify({
          vaultId: tab.vaultId,
          objId: tab.objId,
          path: tab.path,
          nameNext: nameNextText,
        }),
      })
      if (result.code !== 0) {
        throw new Error(result.message || 'rename failed')
      }
      const data = result.data || {}
      const pathNext = normalizeVaultPath(data.pathNext, false)
      const sqlData = data.sqlData && typeof data.sqlData === 'object'
        ? data.sqlData as Record<string, unknown>
        : null
      runInAction(() => {
        if (this.tabItemsByPseudoId[tabPseudoId] !== tab) return
        delete this.tabPseudoIdByPathKey[getPathKey(tab.vaultId, tab.path)]
        tab.path = pathNext
        tab.name = nameNextText
        tab.objId = `${sqlData?.objId ?? tab.objId}`
        tab.isPathEditing = false
        tab.messageStatus = 'success'
        tab.messageText = `renamed to ${nameNextText}`
        this.tabPseudoIdByPathKey[getPathKey(tab.vaultId, tab.path)] = tabPseudoId
      })
      return { isSuccess: true, messageText: tab.messageText, data }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'rename failed'
      runInAction(() => {
        if (this.tabItemsByPseudoId[tabPseudoId] !== tab) return
        tab.renameErrorText = messageText
        tab.isPathEditing = false
        tab.messageStatus = 'error'
        tab.messageText = messageText
      })
      return { isSuccess: false, messageText, data: null }
    } finally {
      runInAction(() => {
        if (this.tabItemsByPseudoId[tabPseudoId] === tab) {
          tab.isRenaming = false
        }
      })
    }
  }
}

export const mainTabStore = new MainTabStore()
