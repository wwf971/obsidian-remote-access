import { makeAutoObservable, runInAction } from 'mobx'
import { requestJsonWithAuth } from '../auth/requestAuth'
import type { ObsidianAccessPointItem } from './vaultStore'

export type SideBarTreeSourceData = Record<string, unknown> | null

export type SideBarTreeItem = {
  itemPseudoId: string
  itemParentPseudoId: string
  vaultId: string
  name: string
  path: string
  isDir: boolean
  smbData: SideBarTreeSourceData
  sqlData: SideBarTreeSourceData
  indexData: SideBarTreeSourceData
  childrenPseudoIds: string[]
  childrenLoadState: 'idle' | 'loading' | 'loaded' | 'load-failed'
  childrenErrorText: string
  isExpanded: boolean
}

export function createPseudoId() {
  const chars = '0123456789abcdefghijklmnopqrstuvwxyz'
  const values = new Uint8Array(12)
  crypto.getRandomValues(values)
  return Array.from(values, (value) => chars[value % chars.length]).join('')
}

export function normalizeVaultPath(pathValue: unknown, isDir?: boolean) {
  const segments = `${pathValue ?? ''}`.trim().replace(/\\/g, '/').split('/').filter(Boolean)
  if (segments.length === 0) return '/'
  const path = `/${segments.join('/')}`
  return isDir === true ? `${path}/` : path
}

export function getVaultPathParent(pathValue: unknown) {
  const segments = normalizeVaultPath(pathValue).split('/').filter(Boolean)
  segments.pop()
  return segments.length > 0 ? `/${segments.join('/')}/` : '/'
}

function getPathKey(vaultId: string, path: string) {
  return `${vaultId}\n${path}`
}

export class SideBarTreeStore {
  itemRootPseudoIds: string[] = []
  itemDataByPseudoId: Record<string, SideBarTreeItem> = {}
  itemPseudoIdByPathKey: Record<string, string> = {}
  itemPseudoIdSelected = ''
  itemPseudoIdFocused = ''
  itemPseudoIdReveal = ''
  requestSeqByItemPseudoId: Record<string, number> = {}
  loadPromiseByItemPseudoId: Record<string, Promise<{ isSuccess: boolean, messageText: string }> | undefined> = {}

  constructor() {
    makeAutoObservable(this, {
      loadPromiseByItemPseudoId: false,
    }, { autoBind: true })
  }

  get treeViewData() {
    return {
      itemRootIds: this.itemRootPseudoIds,
      itemDataById: Object.fromEntries(Object.values(this.itemDataByPseudoId).map((item) => [
        item.itemPseudoId,
        {
          id: item.itemPseudoId,
          text: item.name,
          isLeaf: !item.isDir,
          isExpanded: item.isExpanded,
          childrenIds: item.childrenPseudoIds,
          childrenLoadState: item.childrenLoadState,
          childrenErrorMessage: item.childrenErrorText,
          sourceData: item,
        },
      ])),
      itemSelectedId: this.itemPseudoIdSelected,
    }
  }

  ensureVaultRoots(vaultItems: ObsidianAccessPointItem[]) {
    const rootPseudoIds: string[] = []
    for (const vaultItem of vaultItems) {
      const path = '/'
      const pathKey = getPathKey(vaultItem.vaultId, path)
      const itemPseudoId = this.itemPseudoIdByPathKey[pathKey] || createPseudoId()
      const itemExisting = this.itemDataByPseudoId[itemPseudoId]
      this.itemPseudoIdByPathKey[pathKey] = itemPseudoId
      this.itemDataByPseudoId[itemPseudoId] = {
        itemPseudoId,
        itemParentPseudoId: '',
        vaultId: vaultItem.vaultId,
        name: vaultItem.name,
        path,
        isDir: true,
        smbData: {
          pathRoot: vaultItem.pathRoot,
          fileAccessPointId: vaultItem.fileAccessPointId,
          fileAccessSmbEndpointId: vaultItem.fileAccessSmbEndpointId,
        },
        sqlData: { vaultId: vaultItem.vaultId, sourceType: vaultItem.sourceType },
        indexData: null,
        childrenPseudoIds: itemExisting?.childrenPseudoIds || [],
        childrenLoadState: itemExisting?.childrenLoadState || 'idle',
        childrenErrorText: itemExisting?.childrenErrorText || '',
        isExpanded: itemExisting?.isExpanded ?? true,
      }
      rootPseudoIds.push(itemPseudoId)
    }
    this.itemRootPseudoIds = rootPseudoIds
  }

  getItem(itemPseudoId: string) {
    return this.itemDataByPseudoId[itemPseudoId] || null
  }

  getItemByPath(vaultId: string, path: string, isDir = true) {
    const pathNormalized = normalizeVaultPath(path, isDir)
    const itemPseudoId = this.itemPseudoIdByPathKey[getPathKey(vaultId, pathNormalized)] || ''
    return this.getItem(itemPseudoId)
  }

  setItemExpanded(itemPseudoId: string, isExpanded: boolean) {
    const item = this.getItem(itemPseudoId)
    if (item?.isDir) {
      item.isExpanded = isExpanded
    }
  }

  setItemSelected(itemPseudoId: string) {
    if (this.itemDataByPseudoId[itemPseudoId]) {
      this.itemPseudoIdSelected = itemPseudoId
    }
  }

  setItemFocused(itemPseudoId: string) {
    this.itemPseudoIdFocused = this.itemDataByPseudoId[itemPseudoId] ? itemPseudoId : ''
  }

  setItemReveal(itemPseudoId: string) {
    this.itemPseudoIdReveal = this.itemDataByPseudoId[itemPseudoId] ? itemPseudoId : ''
  }

  clearItemReveal(itemPseudoId = '') {
    if (!itemPseudoId || this.itemPseudoIdReveal === itemPseudoId) {
      this.itemPseudoIdReveal = ''
    }
  }

  requestLoadChildren(itemPseudoId: string, config: { isForceReload?: boolean } = {}) {
    const promiseExisting = this.loadPromiseByItemPseudoId[itemPseudoId]
    if (promiseExisting) {
      return promiseExisting
    }
    const promise = this.requestLoadChildrenRun(itemPseudoId, config)
    this.loadPromiseByItemPseudoId[itemPseudoId] = promise
    void promise.finally(() => {
      if (this.loadPromiseByItemPseudoId[itemPseudoId] === promise) {
        delete this.loadPromiseByItemPseudoId[itemPseudoId]
      }
    })
    return promise
  }

  async requestLoadChildrenRun(itemPseudoId: string, config: { isForceReload?: boolean } = {}) {
    const item = this.getItem(itemPseudoId)
    if (!item?.isDir) {
      return { isSuccess: false, messageText: 'folder not found' }
    }
    if (item.childrenLoadState === 'loaded' && !config.isForceReload) {
      return { isSuccess: true, messageText: '' }
    }
    const requestSeq = (this.requestSeqByItemPseudoId[itemPseudoId] || 0) + 1
    this.requestSeqByItemPseudoId[itemPseudoId] = requestSeq
    runInAction(() => {
      item.childrenLoadState = 'loading'
      item.childrenErrorText = ''
    })
    try {
      const result = await requestJsonWithAuth('/vault/tree/children', {
        method: 'POST',
        body: JSON.stringify({
          vaultId: item.vaultId,
          path: item.path,
          limit: 500,
        }),
      })
      if (result.code !== 0) {
        throw new Error(result.message || 'folder load failed')
      }
      const data = result.data || {}
      const itemsRaw = Array.isArray(data.items) ? data.items : []
      runInAction(() => {
        if (this.requestSeqByItemPseudoId[itemPseudoId] !== requestSeq) return
        const childrenPseudoIds: string[] = []
        for (const childRaw of itemsRaw) {
          const isDir = childRaw?.isDir === true
          const path = normalizeVaultPath(childRaw?.path, isDir)
          const pathKey = getPathKey(item.vaultId, path)
          const childPseudoId = this.itemPseudoIdByPathKey[pathKey] || createPseudoId()
          const childExisting = this.itemDataByPseudoId[childPseudoId]
          this.itemPseudoIdByPathKey[pathKey] = childPseudoId
          this.itemDataByPseudoId[childPseudoId] = {
            itemPseudoId: childPseudoId,
            itemParentPseudoId: itemPseudoId,
            vaultId: item.vaultId,
            name: `${childRaw?.name ?? ''}`,
            path,
            isDir,
            smbData: childRaw?.smbData && typeof childRaw.smbData === 'object' ? childRaw.smbData : null,
            sqlData: childRaw?.sqlData && typeof childRaw.sqlData === 'object' ? childRaw.sqlData : null,
            indexData: childRaw?.indexData && typeof childRaw.indexData === 'object' ? childRaw.indexData : null,
            childrenPseudoIds: childExisting?.childrenPseudoIds || [],
            childrenLoadState: childExisting?.childrenLoadState || 'idle',
            childrenErrorText: childExisting?.childrenErrorText || '',
            isExpanded: childExisting?.isExpanded || false,
          }
          childrenPseudoIds.push(childPseudoId)
        }
        item.childrenPseudoIds = childrenPseudoIds
        item.childrenLoadState = 'loaded'
        item.childrenErrorText = ''
      })
      return { isSuccess: true, messageText: '' }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'folder load failed'
      runInAction(() => {
        if (this.requestSeqByItemPseudoId[itemPseudoId] !== requestSeq) return
        item.childrenLoadState = 'load-failed'
        item.childrenErrorText = messageText
      })
      return { isSuccess: false, messageText }
    }
  }

  updateFilePath(itemPseudoId: string, pathNext: string, sqlData: SideBarTreeSourceData) {
    const item = this.getItem(itemPseudoId)
    if (!item || item.isDir) return
    delete this.itemPseudoIdByPathKey[getPathKey(item.vaultId, item.path)]
    item.path = normalizeVaultPath(pathNext, false)
    item.name = item.path.split('/').filter(Boolean).pop() || item.name
    item.sqlData = sqlData || item.sqlData
    if (item.smbData) {
      item.smbData = { ...item.smbData, name: item.name }
    }
    this.itemPseudoIdByPathKey[getPathKey(item.vaultId, item.path)] = itemPseudoId
  }
}

export const sideBarTreeStore = new SideBarTreeStore()
