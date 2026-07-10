import { makeAutoObservable, runInAction } from 'mobx'
import {
  buildSmbChildPath,
  createSmbFolderExplorerState,
  normalizeSmbPath,
  type SmbFolderExplorerMessageState,
  type SmbFolderExplorerState,
} from '@wwf971/file-access-smb'
import { resolveWebSocketUrl } from '../../publicPath'
import { requestJsonWithAuth } from '../auth/requestAuth'
import { authStore } from './appStore'

export type ObsidianAccessPointItem = {
  vaultId: string
  name: string
  description: string
  fileAccessSmbEndpointId: string
  fileAccessPointId: string
  fileAccessPointName: string
  pathRoot: string
  sourceType: string
  isDeletable: boolean
}

type RootCheckState = {
  status: 'idle' | 'loading' | 'success' | 'error'
  messageText: string
}

type TestItemState = {
  isInitialized: boolean
  isInitializing: boolean
  isLoadingAccessPoints: boolean
  isCheckingRoot: boolean
  messageText: string
}

export type TaskItem = {
  taskId: string
  vaultId: string
  taskType: string
  taskStatus: number
  taskStatusText: string
  taskInfo: Record<string, any>
  createAt?: string
  createAtTimezone?: number
  updateAt?: string
  updateAtTimezone?: number
  startedAt?: string
  startedAtTimezone?: number
  finishedAt?: string
  finishedAtTimezone?: number
}

export type SearchLineHit = {
  lineNo?: number
  text: string
  highlightText: string
}

export type SearchResultItem = {
  objId: string
  vaultId: string
  name: string
  path: string
  isDir?: boolean
  isBinary?: boolean
  suffix?: string
  sizeBytes?: number
  referenceCount?: number
  score?: number
  highlight: Record<string, string[]>
  lineHits: SearchLineHit[]
}

export type AssetReferenceLineItem = {
  lineNo?: number
  lineText: string
  linkText: string
}

export type AssetReferenceNoteItem = {
  objId: string
  vaultId: string
  name: string
  path: string
  lineItems: AssetReferenceLineItem[]
}

type IndexUpdateTarget = {
  rowId: string
  name: string
  isDirectory: boolean
  smbPath: string
  vaultPath: string
}

type IndexUpdateState = {
  isRecursiveForDir: boolean
  isUpdatingIndex: boolean
  isTaskListLoading: boolean
  isSearching: boolean
  isClearingIndexData: boolean
  taskMessageStatus: 'idle' | 'loading' | 'success' | 'error'
  taskMessageText: string
  taskIds: string[]
  taskIdSelected: string
  taskIdsSelected: string[]
  taskSearchText: string
  taskItemsById: Record<string, TaskItem>
  searchQueryText: string
  searchMessageStatus: 'idle' | 'loading' | 'success' | 'error'
  searchMessageText: string
  searchResultItems: SearchResultItem[]
  clearMessageStatus: 'idle' | 'loading' | 'success' | 'error'
  clearMessageText: string
  isPreviewOpen: boolean
  isPreviewLoading: boolean
  previewTitleText: string
  previewPath: string
  previewContentText: string
  previewMessageStatus: 'idle' | 'loading' | 'success' | 'error'
  previewMessageText: string
  isPreviewDecodeLossy: boolean
}

type AssetSearchState = {
  assetQueryText: string
  assetIds: string[]
  assetObjIdSelected: string
  assetItemsById: Record<string, SearchResultItem>
  referenceItems: AssetReferenceNoteItem[]
  assetPageOffset: number
  assetPageLimit: number
  assetTotalValue: number
  isAssetMore: boolean
  isAssetReferencedOnly: boolean
  assetControlScrollLeft: number
  isAssetSearching: boolean
  isReferenceLoading: boolean
  assetMessageStatus: 'idle' | 'loading' | 'success' | 'error'
  assetMessageText: string
  referenceMessageStatus: 'idle' | 'loading' | 'success' | 'error'
  referenceMessageText: string
}

class VaultStore {
  vaultIdSelected = ''
  vaultItemsById: Record<string, ObsidianAccessPointItem> = {}
  vaultIdList: string[] = []
  rootCheckStateByVaultId: Record<string, RootCheckState> = {}
  explorerStateByVaultId: Record<string, SmbFolderExplorerState> = {}
  testStateByKey: Record<string, TestItemState> = {}
  indexUpdateStateByVaultId: Record<string, IndexUpdateState> = {}
  assetSearchStateByVaultId: Record<string, AssetSearchState> = {}
  eventSocket: WebSocket | null = null
  eventToken = ''
  eventReconnectTimerId = 0
  taskRefreshTimerIdByVaultId: Record<string, number> = {}

  constructor() {
    makeAutoObservable(this, {
      eventSocket: false,
      eventToken: false,
      eventReconnectTimerId: false,
      taskRefreshTimerIdByVaultId: false,
    }, { autoBind: true })
  }

  get obsidianAccessPointItems() {
    return this.vaultIdList.map((vaultId) => this.vaultItemsById[vaultId]).filter(Boolean)
  }

  get accessPointSelected() {
    return this.vaultItemsById[this.vaultIdSelected] || null
  }

  getTestState(testKey: string) {
    const key = `${testKey || ''}`.trim()
    if (!this.testStateByKey[key]) {
      this.testStateByKey[key] = {
        isInitialized: false,
        isInitializing: false,
        isLoadingAccessPoints: false,
        isCheckingRoot: false,
        messageText: '',
      }
    }
    return this.testStateByKey[key]
  }

  async initializeTestItem(testKey: string) {
    const state = this.getTestState(testKey)
    if (state.isInitialized || state.isInitializing) return
    runInAction(() => {
      state.isInitializing = true
      state.messageText = ''
    })
    try {
      await this.requestLoadObsidianAccessPoints(testKey)
      runInAction(() => {
        state.isInitialized = true
      })
    } finally {
      runInAction(() => {
        state.isInitializing = false
      })
    }
  }

  setVaultIdSelected(vaultId: string) {
    const nextId = `${vaultId || ''}`.trim()
    if (!nextId || !this.vaultItemsById[nextId]) return
    this.vaultIdSelected = nextId
    const item = this.vaultItemsById[nextId]
    const explorerState = this.getSmbFolderExplorerState(nextId)
    explorerState.path = item.pathRoot || '/'
  }

  getRootCheckState(vaultId: string) {
    const key = `${vaultId || ''}`.trim()
    if (!this.rootCheckStateByVaultId[key]) {
      this.rootCheckStateByVaultId[key] = {
        status: 'idle',
        messageText: '',
      }
    }
    return this.rootCheckStateByVaultId[key]
  }

  getSmbFolderExplorerState(vaultId: string) {
    const key = `${vaultId || ''}`.trim()
    if (!this.explorerStateByVaultId[key]) {
      const item = this.vaultItemsById[key]
      this.explorerStateByVaultId[key] = createSmbFolderExplorerState(item?.pathRoot || '/')
    }
    return this.explorerStateByVaultId[key]
  }

  setSmbFolderExplorerPath(vaultId: string, path: string) {
    this.getSmbFolderExplorerState(vaultId).path = `${path || '/'}`
  }

  setSmbFolderExplorerSelectedRowIds(vaultId: string, rowIds: string[]) {
    this.getSmbFolderExplorerState(vaultId).rowsSelectedId = Array.isArray(rowIds) ? rowIds : []
  }

  setSmbFolderExplorerMessageState(vaultId: string, messageState: SmbFolderExplorerMessageState) {
    this.getSmbFolderExplorerState(vaultId).messageState = messageState
  }

  getIndexUpdateState(vaultId: string) {
    const key = `${vaultId || ''}`.trim()
    if (!this.indexUpdateStateByVaultId[key]) {
      this.indexUpdateStateByVaultId[key] = createIndexUpdateState()
    }
    return this.indexUpdateStateByVaultId[key]
  }

  getAssetSearchState(vaultId: string) {
    const key = `${vaultId || ''}`.trim()
    if (!this.assetSearchStateByVaultId[key]) {
      this.assetSearchStateByVaultId[key] = createAssetSearchState()
    }
    return this.assetSearchStateByVaultId[key]
  }

  setAssetQueryText(vaultId: string, assetQueryText: string) {
    this.getAssetSearchState(vaultId).assetQueryText = `${assetQueryText || ''}`
  }

  setAssetReferencedOnly(vaultId: string, isAssetReferencedOnly: boolean) {
    this.getAssetSearchState(vaultId).isAssetReferencedOnly = isAssetReferencedOnly
  }

  setAssetControlScrollLeft(vaultId: string, assetControlScrollLeft: number) {
    this.getAssetSearchState(vaultId).assetControlScrollLeft = Math.max(0, Number(assetControlScrollLeft || 0))
  }

  setAssetObjIdSelected(vaultId: string, assetObjId: string) {
    const state = this.getAssetSearchState(vaultId)
    const nextObjId = `${assetObjId || ''}`.trim()
    state.assetObjIdSelected = state.assetItemsById[nextObjId] ? nextObjId : ''
    state.referenceItems = []
    state.referenceMessageStatus = 'idle'
    state.referenceMessageText = ''
  }

  dismissAssetSearchMessage(vaultId: string) {
    const state = this.getAssetSearchState(vaultId)
    state.assetMessageStatus = 'idle'
    state.assetMessageText = ''
  }

  dismissAssetReferenceMessage(vaultId: string) {
    const state = this.getAssetSearchState(vaultId)
    state.referenceMessageStatus = 'idle'
    state.referenceMessageText = ''
  }

  async connectFrontendEvent() {
    if (!authStore.token || !authStore.isLoggedIn) {
      this.closeFrontendEvent()
      return
    }
    const token = `${await authStore.getServiceToken() || ''}`.trim()
    if (!token) {
      this.closeFrontendEvent()
      return
    }
    if (
      this.eventSocket
      && this.eventToken === token
      && (this.eventSocket.readyState === WebSocket.CONNECTING || this.eventSocket.readyState === WebSocket.OPEN)
    ) {
      return
    }
    this.closeFrontendEvent()
    this.eventToken = token
    const socket = new WebSocket(resolveWebSocketUrl(`/ws/events?authToken=${encodeURIComponent(token)}`))
    this.eventSocket = socket
    socket.onmessage = (event) => {
      this.handleFrontendEventMessage(`${event.data ?? ''}`)
    }
    socket.onclose = () => {
      if (this.eventSocket === socket) {
        this.eventSocket = null
      }
      if (authStore.isLoggedIn && this.eventToken === token) {
        this.eventReconnectTimerId = window.setTimeout(() => {
          this.connectFrontendEvent()
        }, 4000)
      }
    }
    socket.onerror = () => {
      socket.close()
    }
  }

  closeFrontendEvent() {
    if (this.eventReconnectTimerId) {
      window.clearTimeout(this.eventReconnectTimerId)
      this.eventReconnectTimerId = 0
    }
    const socket = this.eventSocket
    this.eventSocket = null
    this.eventToken = ''
    if (socket && (socket.readyState === WebSocket.CONNECTING || socket.readyState === WebSocket.OPEN)) {
      socket.close()
    }
  }

  handleFrontendEventMessage(eventText: string) {
    let eventData: Record<string, any> = {}
    try {
      eventData = JSON.parse(eventText)
    } catch {
      return
    }
    const eventName = `${eventData.eventName ?? ''}`
    if (eventName === 'taskUpdate') {
      this.scheduleTaskListRefresh(`${eventData.vaultId ?? ''}`)
    }
    if (eventName === 'taskProgressMinor') {
      this.applyTaskProgressMinor(eventData)
    }
  }

  applyTaskProgressMinor(eventData: Record<string, any>) {
    const vaultId = `${eventData.vaultId ?? ''}`.trim()
    const taskId = `${eventData.taskId ?? ''}`.trim()
    if (!vaultId || !taskId || !this.indexUpdateStateByVaultId[vaultId]) {
      return
    }
    const taskInfo = typeof eventData.taskInfo === 'object' && eventData.taskInfo ? eventData.taskInfo : {}
    const seqNext = Number(taskInfo.taskEventSeq ?? 0)
    if (!seqNext) {
      return
    }
    const state = this.getIndexUpdateState(vaultId)
    const taskExisting = state.taskItemsById[taskId]
    const seqExisting = getTaskEventSeq(taskExisting)
    if (seqNext < seqExisting) {
      return
    }
    const taskNext: TaskItem = {
      ...(taskExisting || {
        taskId,
        vaultId,
        taskType: `${eventData.taskType ?? ''}`,
        taskStatus: Number(eventData.taskStatus ?? 1),
        taskStatusText: `${eventData.taskStatusText ?? 'running'}`,
        taskInfo: {},
      }),
      taskInfo: {
        ...(taskExisting?.taskInfo || {}),
        ...taskInfo,
      },
      taskStatus: Number(eventData.taskStatus ?? taskExisting?.taskStatus ?? 1),
      taskStatusText: `${eventData.taskStatusText ?? taskExisting?.taskStatusText ?? 'running'}`,
    }
    state.taskItemsById[taskId] = taskNext
    if (!state.taskIds.includes(taskId)) {
      state.taskIds = [taskId, ...state.taskIds]
    }
    if (!state.taskIdSelected) {
      state.taskIdSelected = taskId
    }
    if (state.taskIdsSelected.length === 0) {
      state.taskIdsSelected = [taskId]
    }
  }

  scheduleTaskListRefresh(vaultId: string) {
    const key = `${vaultId || ''}`.trim()
    if (!key || !this.indexUpdateStateByVaultId[key]) {
      return
    }
    if (this.taskRefreshTimerIdByVaultId[key]) {
      window.clearTimeout(this.taskRefreshTimerIdByVaultId[key])
    }
    this.taskRefreshTimerIdByVaultId[key] = window.setTimeout(() => {
      delete this.taskRefreshTimerIdByVaultId[key]
      void this.requestRefreshTaskList(key, { isSilent: true })
    }, 250)
  }

  getIndexTargetSelected(vaultId: string) {
    return this.getIndexTargetsSelected(vaultId)[0] || null
  }

  getIndexTargetCurrentFolder(vaultId: string): IndexUpdateTarget | null {
    const key = `${vaultId || ''}`.trim()
    const vaultItem = this.vaultItemsById[key]
    if (!vaultItem) {
      return null
    }
    const explorerState = this.getSmbFolderExplorerState(key)
    const smbPath = normalizeSmbPath(explorerState.path || vaultItem.pathRoot || '/')
    const pathParts = smbPath.split('/').filter(Boolean)
    return {
      rowId: 'current-folder',
      name: pathParts[pathParts.length - 1] || '/',
      isDirectory: true,
      smbPath,
      vaultPath: buildVaultPathFromSmbPath(vaultItem.pathRoot, smbPath, true),
    }
  }

  getIndexTargetsSelected(vaultId: string) {
    const key = `${vaultId || ''}`.trim()
    const vaultItem = this.vaultItemsById[key]
    const explorerState = this.getSmbFolderExplorerState(key)
    const rowIdsSelected = explorerState.rowsSelectedId || []
    if (!vaultItem || rowIdsSelected.length === 0) {
      return []
    }
    return rowIdsSelected
      .map((rowIdRaw) => {
        const rowId = `${rowIdRaw || ''}`
        const isDirectory = rowId.startsWith('d:')
        const isFile = rowId.startsWith('f:')
        if (!isDirectory && !isFile) {
          return null
        }
        const itemName = rowId.slice(2)
        const item = (explorerState.items || []).find((entry) => entry.name === itemName && entry.isDirectory === isDirectory)
        if (!item) {
          return null
        }
        const smbPath = buildSmbChildPath(explorerState.path || vaultItem.pathRoot || '/', item.name)
        return {
          rowId,
          name: item.name,
          isDirectory,
          smbPath,
          vaultPath: buildVaultPathFromSmbPath(vaultItem.pathRoot, smbPath, isDirectory),
        }
      })
      .filter((item): item is IndexUpdateTarget => item !== null)
  }

  setIndexUpdateIsRecursiveForDir(vaultId: string, isRecursiveForDir: boolean) {
    this.getIndexUpdateState(vaultId).isRecursiveForDir = isRecursiveForDir
  }

  setIndexSearchQueryText(vaultId: string, searchQueryText: string) {
    this.getIndexUpdateState(vaultId).searchQueryText = `${searchQueryText || ''}`
  }

  setTaskIdSelected(vaultId: string, taskId: string) {
    const state = this.getIndexUpdateState(vaultId)
    const nextTaskId = `${taskId || ''}`.trim()
    state.taskIdSelected = state.taskItemsById[nextTaskId] ? nextTaskId : ''
    if (state.taskIdSelected && state.taskIdsSelected.length === 0) {
      state.taskIdsSelected = [state.taskIdSelected]
    }
  }

  setTaskIdsSelected(vaultId: string, taskIds: string[]) {
    const state = this.getIndexUpdateState(vaultId)
    const nextTaskIds = (Array.isArray(taskIds) ? taskIds : [])
      .map((taskId) => `${taskId || ''}`.trim())
      .filter((taskId) => taskId && state.taskItemsById[taskId])
    state.taskIdsSelected = Array.from(new Set(nextTaskIds))
    state.taskIdSelected = state.taskIdsSelected[0] || ''
  }

  setTaskSearchText(vaultId: string, taskSearchText: string) {
    this.getIndexUpdateState(vaultId).taskSearchText = `${taskSearchText || ''}`
  }

  dismissIndexTaskMessage(vaultId: string) {
    const state = this.getIndexUpdateState(vaultId)
    state.taskMessageStatus = 'idle'
    state.taskMessageText = ''
  }

  dismissIndexSearchMessage(vaultId: string) {
    const state = this.getIndexUpdateState(vaultId)
    state.searchMessageStatus = 'idle'
    state.searchMessageText = ''
  }

  dismissIndexClearMessage(vaultId: string) {
    const state = this.getIndexUpdateState(vaultId)
    state.clearMessageStatus = 'idle'
    state.clearMessageText = ''
  }

  dismissIndexPreviewMessage(vaultId: string) {
    const state = this.getIndexUpdateState(vaultId)
    state.previewMessageStatus = 'idle'
    state.previewMessageText = ''
  }

  closeIndexPreview(vaultId: string) {
    const state = this.getIndexUpdateState(vaultId)
    state.isPreviewOpen = false
    state.isPreviewLoading = false
    state.previewTitleText = ''
    state.previewPath = ''
    state.previewContentText = ''
    state.previewMessageStatus = 'idle'
    state.previewMessageText = ''
    state.isPreviewDecodeLossy = false
  }

  async requestRefreshTaskList(vaultId: string, config: { isSilent?: boolean } = {}) {
    const key = `${vaultId || ''}`.trim()
    const state = this.getIndexUpdateState(key)
    if (!key || state.isTaskListLoading) {
      return { isSuccess: false, messageText: 'task list is loading' }
    }
    runInAction(() => {
      state.isTaskListLoading = true
      if (!config.isSilent) {
        state.taskMessageStatus = 'loading'
        state.taskMessageText = 'loading task list'
      }
    })
    try {
      const result = await requestJsonWithAuth('/task/list', {
        method: 'POST',
        body: JSON.stringify({
          vaultId: key,
          limit: 20,
        }),
      })
      if (result.code !== 0) {
        throw new Error(result.message || 'task list failed')
      }
      const itemsRaw = Array.isArray(result.data) ? result.data : []
      const items = itemsRaw.map((item) => normalizeTaskItem(item)).filter((item) => item.taskId)
      runInAction(() => {
        state.taskItemsById = Object.fromEntries(items.map((item) => {
          const taskExisting = state.taskItemsById[item.taskId]
          return [item.taskId, mergeTaskItemWithExisting(taskExisting, item)]
        }))
        state.taskIds = items.map((item) => item.taskId)
        if (state.taskIdSelected && !state.taskItemsById[state.taskIdSelected]) {
          state.taskIdSelected = ''
        }
        state.taskIdsSelected = state.taskIdsSelected.filter((taskId) => state.taskItemsById[taskId])
        if (!state.taskIdSelected && state.taskIdsSelected.length > 0) {
          state.taskIdSelected = state.taskIdsSelected[0]
        }
        if (!config.isSilent) {
          state.taskMessageStatus = 'success'
          state.taskMessageText = items.length > 0 ? `${items.length} task(s)` : 'no task'
        }
      })
      return { isSuccess: true, messageText: state.taskMessageText }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'task list failed'
      runInAction(() => {
        if (!config.isSilent) {
          state.taskMessageStatus = 'error'
          state.taskMessageText = messageText
        }
      })
      return { isSuccess: false, messageText }
    } finally {
      runInAction(() => {
        state.isTaskListLoading = false
      })
    }
  }

  async requestDeleteTask(vaultId: string, taskId: string) {
    return this.requestDeleteTasks(vaultId, [taskId])
  }

  async requestDeleteTasks(vaultId: string, taskIds: string[]) {
    const key = `${vaultId || ''}`.trim()
    const taskIdList = Array.from(new Set((Array.isArray(taskIds) ? taskIds : [])
      .map((taskId) => `${taskId || ''}`.trim())
      .filter(Boolean)))
    const state = this.getIndexUpdateState(key)
    const taskItems = taskIdList.map((taskId) => state.taskItemsById[taskId]).filter(Boolean)
    if (!key || taskItems.length === 0) {
      return { isSuccess: false, messageText: 'select task item(s)' }
    }
    if (taskItems.some((taskItem) => taskItem.taskStatus === 1)) {
      runInAction(() => {
        state.taskMessageStatus = 'error'
        state.taskMessageText = 'running task cannot be deleted'
      })
      return { isSuccess: false, messageText: state.taskMessageText }
    }
    runInAction(() => {
      state.taskMessageStatus = 'loading'
      state.taskMessageText = `deleting ${taskItems.length} task item(s)`
    })
    try {
      for (const taskItem of taskItems) {
        const result = await requestJsonWithAuth('/task/delete', {
          method: 'POST',
          body: JSON.stringify({ taskId: taskItem.taskId }),
        })
        if (result.code !== 0) {
          throw new Error(result.message || 'task delete failed')
        }
      }
      runInAction(() => {
        const taskIdDeletedSet = new Set(taskItems.map((taskItem) => taskItem.taskId))
        for (const taskId of taskIdDeletedSet) {
          delete state.taskItemsById[taskId]
        }
        state.taskIds = state.taskIds.filter((id) => !taskIdDeletedSet.has(id))
        state.taskIdsSelected = state.taskIdsSelected.filter((id) => !taskIdDeletedSet.has(id))
        if (state.taskIdSelected && taskIdDeletedSet.has(state.taskIdSelected)) {
          state.taskIdSelected = ''
        }
        state.taskMessageStatus = 'success'
        state.taskMessageText = `${taskItems.length} task item(s) deleted`
      })
      return { isSuccess: true, messageText: state.taskMessageText }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'task delete failed'
      runInAction(() => {
        state.taskMessageStatus = 'error'
        state.taskMessageText = messageText
      })
      return { isSuccess: false, messageText }
    }
  }

  async requestUpdateIndexSelected(vaultId: string, config: { indexMode?: 'full' | 'pathOnly' } = {}) {
    const key = `${vaultId || ''}`.trim()
    const state = this.getIndexUpdateState(key)
    const targetsSelected = this.getIndexTargetsSelected(key)
    const targetCurrentFolder = this.getIndexTargetCurrentFolder(key)
    const targets = targetsSelected.length > 0 ? targetsSelected : (targetCurrentFolder ? [targetCurrentFolder] : [])
    const indexMode = config.indexMode === 'pathOnly' ? 'pathOnly' : 'full'
    const isPathOnly = indexMode === 'pathOnly'
    if (targets.length === 0) {
      runInAction(() => {
        state.taskMessageStatus = 'error'
        state.taskMessageText = 'no update target'
      })
      return { isSuccess: false, messageText: state.taskMessageText }
    }
    runInAction(() => {
      state.isUpdatingIndex = true
      state.taskMessageStatus = 'loading'
      state.taskMessageText = `${isPathOnly ? 'updating path index' : 'updating index'} for ${targets.length} item(s)`
    })
    try {
      const results = []
      for (const target of targets) {
        const url = isPathOnly
          ? (target.isDirectory ? '/update/dir/path-only' : '/update/file/path-only')
          : (target.isDirectory ? '/update/dir' : '/update/file')
        const requestData: Record<string, unknown> = {
          vaultId: key,
          path: target.vaultPath,
          isCreateTask: true,
          isIndexNow: true,
          isCheckMissingItems: true,
          indexMode,
        }
        if (target.isDirectory) {
          requestData.isRecursive = state.isRecursiveForDir
        }
        const result = await requestJsonWithAuth(url, {
          method: 'POST',
          body: JSON.stringify(requestData),
        })
        if (result.code !== 0) {
          throw new Error(result.message || `index update failed: ${target.vaultPath}`)
        }
        results.push(result.data || {})
      }
      const countSeen = results.reduce((sum, item) => sum + Number(item.countSeen ?? 0), 0)
      const countIndexed = results.reduce((sum, item) => sum + Number(item.countIndexMetadataAndContent ?? 0), 0)
      const countIndexedMetadataOnly = results.reduce((sum, item) => sum + Number(item.countIndexMetadataOnly ?? 0), 0)
      const messageText = `${isPathOnly ? 'path index update' : 'index update'} done: ${targets.length} item(s), seen ${countSeen}, indexed ${countIndexed}`
      runInAction(() => {
        state.taskMessageStatus = 'success'
        state.taskMessageText = `${messageText}, metadata only ${countIndexedMetadataOnly}`
      })
      void this.requestRefreshTaskList(key, { isSilent: true })
      return { isSuccess: true, messageText }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'index update failed'
      runInAction(() => {
        state.taskMessageStatus = 'error'
        state.taskMessageText = messageText
      })
      return { isSuccess: false, messageText }
    } finally {
      runInAction(() => {
        state.isUpdatingIndex = false
      })
    }
  }

  async requestSearchAssets(vaultId: string, config: { isNextPage?: boolean } = {}) {
    const key = `${vaultId || ''}`.trim()
    const state = this.getAssetSearchState(key)
    if (!key || state.isAssetSearching) {
      return { isSuccess: false, messageText: 'asset search is running' }
    }
    if (!`${state.assetQueryText || ''}`.trim() && !state.isAssetReferencedOnly) {
      runInAction(() => {
        state.assetMessageStatus = 'error'
        state.assetMessageText = 'enter asset search text, or enable referenced only'
      })
      return { isSuccess: false, messageText: state.assetMessageText }
    }
    const offsetNext = config.isNextPage ? state.assetPageOffset + state.assetIds.length : 0
    runInAction(() => {
      state.isAssetSearching = true
      state.assetMessageStatus = 'loading'
      state.assetMessageText = 'searching indexed assets'
      if (!config.isNextPage) {
        state.referenceItems = []
        state.referenceMessageStatus = 'idle'
        state.referenceMessageText = ''
      }
    })
    try {
      const result = await requestJsonWithAuth('/asset/search', {
        method: 'POST',
        body: JSON.stringify({
          vaultId: key,
          query: state.assetQueryText,
          offset: offsetNext,
          limit: state.assetPageLimit,
          isReferencedOnly: state.isAssetReferencedOnly,
        }),
      })
      if (result.code !== 0) {
        throw new Error(result.message || 'asset search failed')
      }
      const data = result.data || {}
      const itemsRaw = Array.isArray(data.items) ? data.items : []
      const items = itemsRaw.map((item) => normalizeSearchResultItem(item)).filter((item) => item.objId)
      runInAction(() => {
        if (!config.isNextPage) {
          state.assetItemsById = {}
          state.assetIds = []
        }
        for (const item of items) {
          state.assetItemsById[item.objId] = item
        }
        const idExistingSet = new Set(state.assetIds)
        state.assetIds = [
          ...state.assetIds,
          ...items.map((item) => item.objId).filter((objId) => !idExistingSet.has(objId)),
        ]
        state.assetPageOffset = Number(data.offset ?? offsetNext)
        state.assetTotalValue = Number(data.totalValue ?? 0)
        state.isAssetMore = data.isMore === true
        if (state.assetObjIdSelected && !state.assetItemsById[state.assetObjIdSelected]) {
          state.assetObjIdSelected = ''
        }
        if (!state.assetObjIdSelected && state.assetIds[0]) {
          state.assetObjIdSelected = state.assetIds[0]
        }
        state.assetMessageStatus = 'success'
        state.assetMessageText = state.assetIds.length > 0
          ? `${state.assetIds.length} asset(s) loaded${state.isAssetMore ? ', more available' : ''}`
          : 'no asset'
      })
      if (!config.isNextPage && state.assetObjIdSelected) {
        void this.requestLoadAssetReferences(key, state.assetObjIdSelected)
      }
      return { isSuccess: true, messageText: state.assetMessageText }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'asset search failed'
      runInAction(() => {
        state.assetMessageStatus = 'error'
        state.assetMessageText = messageText
      })
      return { isSuccess: false, messageText }
    } finally {
      runInAction(() => {
        state.isAssetSearching = false
      })
    }
  }

  async requestLoadAssetReferences(vaultId: string, assetObjId: string) {
    const key = `${vaultId || ''}`.trim()
    const objId = `${assetObjId || ''}`.trim()
    const state = this.getAssetSearchState(key)
    if (!key || !objId || state.isReferenceLoading) {
      return { isSuccess: false, messageText: 'select one asset' }
    }
    runInAction(() => {
      state.isReferenceLoading = true
      state.referenceMessageStatus = 'loading'
      state.referenceMessageText = 'loading note references'
    })
    try {
      const result = await requestJsonWithAuth('/asset/reference/list', {
        method: 'POST',
        body: JSON.stringify({
          vaultId: key,
          assetObjId: objId,
          size: 50,
          lineSize: 100,
        }),
      })
      if (result.code !== 0) {
        throw new Error(result.message || 'asset reference load failed')
      }
      const data = result.data || {}
      const itemsRaw = Array.isArray(data.items) ? data.items : []
      const items = itemsRaw.map((item) => normalizeAssetReferenceNoteItem(item)).filter((item) => item.objId)
      runInAction(() => {
        state.referenceItems = items
        state.referenceMessageStatus = 'success'
        state.referenceMessageText = items.length > 0 ? `${items.length} note(s)` : 'no note reference'
      })
      return { isSuccess: true, messageText: state.referenceMessageText }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'asset reference load failed'
      runInAction(() => {
        state.referenceMessageStatus = 'error'
        state.referenceMessageText = messageText
      })
      return { isSuccess: false, messageText }
    } finally {
      runInAction(() => {
        state.isReferenceLoading = false
      })
    }
  }

  async requestOpenSearchResultPreview(vaultId: string, resultItem: SearchResultItem) {
    const key = `${vaultId || ''}`.trim()
    const state = this.getIndexUpdateState(key)
    const path = `${resultItem?.path ?? ''}`.trim()
    if (!key || !path) {
      return { isSuccess: false, messageText: 'preview path is empty' }
    }
    runInAction(() => {
      state.isPreviewOpen = true
      state.isPreviewLoading = true
      state.previewTitleText = resultItem.name || path
      state.previewPath = path
      state.previewContentText = ''
      state.previewMessageStatus = 'loading'
      state.previewMessageText = `loading ${path}`
      state.isPreviewDecodeLossy = false
    })
    try {
      const result = await requestJsonWithAuth('/vault/file/text', {
        method: 'POST',
        body: JSON.stringify({
          vaultId: key,
          path,
        }),
      })
      if (result.code !== 0) {
        throw new Error(result.message || 'preview failed')
      }
      const data = result.data || {}
      runInAction(() => {
        state.previewContentText = `${data.contentText ?? ''}`
        state.previewMessageStatus = data.isDecodeLossy ? 'error' : 'success'
        state.previewMessageText = data.isDecodeLossy ? 'loaded with utf-8 decode replacement' : 'loaded'
        state.isPreviewDecodeLossy = data.isDecodeLossy === true
      })
      return { isSuccess: true, messageText: state.previewMessageText }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'preview failed'
      runInAction(() => {
        state.previewMessageStatus = 'error'
        state.previewMessageText = messageText
      })
      return { isSuccess: false, messageText }
    } finally {
      runInAction(() => {
        state.isPreviewLoading = false
      })
    }
  }

  async requestSearchIndex(vaultId: string) {
    const key = `${vaultId || ''}`.trim()
    const state = this.getIndexUpdateState(key)
    const query = `${state.searchQueryText || ''}`.trim()
    if (!query) {
      runInAction(() => {
        state.searchMessageStatus = 'error'
        state.searchMessageText = 'enter search text'
        state.searchResultItems = []
      })
      return { isSuccess: false, messageText: state.searchMessageText }
    }
    runInAction(() => {
      state.isSearching = true
      state.searchMessageStatus = 'loading'
      state.searchMessageText = `searching: ${query}`
    })
    try {
      const result = await requestJsonWithAuth('/search/query', {
        method: 'POST',
        body: JSON.stringify({
          vaultId: key,
          query,
          size: 30,
          lineSize: 20,
        }),
      })
      if (result.code !== 0) {
        throw new Error(result.message || 'search failed')
      }
      const data = result.data || {}
      const itemsRaw = Array.isArray(data.items) ? data.items : []
      const items = itemsRaw.map((item) => normalizeSearchResultItem(item)).filter((item) => item.objId)
      runInAction(() => {
        state.searchResultItems = items
        state.searchMessageStatus = 'success'
        state.searchMessageText = `${items.length} result(s)`
      })
      return { isSuccess: true, messageText: state.searchMessageText }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'search failed'
      runInAction(() => {
        state.searchMessageStatus = 'error'
        state.searchMessageText = messageText
      })
      return { isSuccess: false, messageText }
    } finally {
      runInAction(() => {
        state.isSearching = false
      })
    }
  }

  async requestClearIndexData(vaultId: string) {
    const key = `${vaultId || ''}`.trim()
    const state = this.getIndexUpdateState(key)
    if (!key || state.isClearingIndexData) {
      return { isSuccess: false, messageText: 'clear is running' }
    }
    runInAction(() => {
      state.isClearingIndexData = true
      state.clearMessageStatus = 'loading'
      state.clearMessageText = 'clearing database objects and index'
    })
    try {
      const result = await requestJsonWithAuth('/index/vault/clear', {
        method: 'POST',
        body: JSON.stringify({ vaultId: key }),
      })
      if (result.code !== 0) {
        throw new Error(result.message || 'clear failed')
      }
      const data = result.data || {}
      const messageText = `cleared obj ${data.countObjDeleted ?? 0}, task ${data.countTaskDeleted ?? 0}, index ${data.countEsDeleted ?? 0}`
      runInAction(() => {
        state.taskIds = []
        state.taskItemsById = {}
        state.taskIdSelected = ''
        state.searchResultItems = []
        state.clearMessageStatus = 'success'
        state.clearMessageText = messageText
      })
      return { isSuccess: true, messageText }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'clear failed'
      runInAction(() => {
        state.clearMessageStatus = 'error'
        state.clearMessageText = messageText
      })
      return { isSuccess: false, messageText }
    } finally {
      runInAction(() => {
        state.isClearingIndexData = false
      })
    }
  }

  async requestLoadObsidianAccessPoints(testKey = '2a') {
    const state = this.getTestState(testKey)
    runInAction(() => {
      state.isLoadingAccessPoints = true
      state.messageText = ''
    })
    try {
      const result = await requestJsonWithAuth('/vault/list', { method: 'POST', body: JSON.stringify({}) })
      if (result.code !== 0) {
        throw new Error(result.message || 'access point list failed')
      }
      const itemsRaw = Array.isArray(result.data) ? result.data : []
      const items = itemsRaw.map((item) => normalizeObsidianAccessPointItem(item)).filter((item) => item.vaultId)
      runInAction(() => {
        this.vaultItemsById = Object.fromEntries(items.map((item) => [item.vaultId, item]))
        this.vaultIdList = items.map((item) => item.vaultId)
        if (!this.vaultIdSelected || !this.vaultItemsById[this.vaultIdSelected]) {
          this.vaultIdSelected = items[0]?.vaultId || ''
        }
        items.forEach((item) => {
          const explorerState = this.getSmbFolderExplorerState(item.vaultId)
          if (!explorerState.path || explorerState.path === '/') {
            explorerState.path = item.pathRoot || '/'
          }
        })
        state.messageText = items.length > 0 ? 'access points loaded' : 'no access points configured'
      })
      return { isSuccess: true, messageText: state.messageText }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'access point list failed'
      runInAction(() => {
        state.messageText = messageText
      })
      return { isSuccess: false, messageText }
    } finally {
      runInAction(() => {
        state.isLoadingAccessPoints = false
      })
    }
  }

  async requestCheckRoot(vaultId: string, testKey = '2a') {
    const key = `${vaultId || ''}`.trim()
    const rootState = this.getRootCheckState(key)
    const testState = this.getTestState(testKey)
    runInAction(() => {
      rootState.status = 'loading'
      rootState.messageText = 'checking root folder'
      testState.isCheckingRoot = true
    })
    try {
      const result = await requestJsonWithAuth('/vault/root/check', {
        method: 'POST',
        body: JSON.stringify({ vaultId: key }),
      })
      if (result.code !== 0) {
        throw new Error(result.message || 'root folder check failed')
      }
      const data = result.data || {}
      runInAction(() => {
        const explorerState = this.getSmbFolderExplorerState(key)
        explorerState.path = `${data.path ?? this.vaultItemsById[key]?.pathRoot ?? '/'}`
        explorerState.items = Array.isArray(data.items) ? data.items as any : []
        explorerState.rowsSelectedId = []
        rootState.status = 'success'
        rootState.messageText = `root folder exists, ${explorerState.items.length} item(s)`
      })
      return { isSuccess: true, messageText: rootState.messageText }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'root folder check failed'
      runInAction(() => {
        rootState.status = 'error'
        rootState.messageText = messageText
      })
      return { isSuccess: false, messageText }
    } finally {
      runInAction(() => {
        testState.isCheckingRoot = false
      })
    }
  }

  async requestSmbFolderExplorerList(vaultId: string, path: string) {
    const key = `${vaultId || ''}`.trim()
    const explorerState = this.getSmbFolderExplorerState(key)
    if (explorerState.isExploring) {
      return { isSuccess: false, messageText: 'folder is loading' }
    }
    runInAction(() => {
      explorerState.isExploring = true
    })
    try {
      const result = await requestJsonWithAuth('/vault/explore/list', {
        method: 'POST',
        body: JSON.stringify({
          vaultId: key,
          path,
        }),
      })
      if (result.code !== 0) {
        throw new Error(result.message || 'folder list failed')
      }
      const data = result.data || {}
      runInAction(() => {
        explorerState.path = `${data.path ?? path ?? '/'}`
        explorerState.items = Array.isArray(data.items) ? data.items as any : []
        const rowIdSet = new Set(explorerState.items.map((item) => `${item.isDirectory ? 'd' : 'f'}:${item.name}`))
        explorerState.rowsSelectedId = explorerState.rowsSelectedId.filter((rowId) => rowIdSet.has(rowId))
      })
      return { isSuccess: true, messageText: 'loaded' }
    } catch (error) {
      const messageText = error instanceof Error ? error.message : 'folder list failed'
      return { isSuccess: false, messageText }
    } finally {
      runInAction(() => {
        explorerState.isExploring = false
      })
    }
  }
}

class TabStore {
  tabItemsById: Record<string, Record<string, unknown>> = {}
  tabIdActive = ''

  constructor() {
    makeAutoObservable(this, {}, { autoBind: true })
  }
}

export const vaultStore = new VaultStore()
export const tabStore = new TabStore()

export function getObsidianAccessPointSourceLabel(item: ObsidianAccessPointItem | null) {
  const sourceType = `${item?.sourceType ?? ''}`.toLowerCase()
  if (sourceType === 'config') return 'CONFIG'
  if (sourceType === 'database') return 'DB'
  return sourceType.toUpperCase() || '-'
}

function normalizeObsidianAccessPointItem(item: any): ObsidianAccessPointItem {
  const vaultId = `${item?.vaultId ?? ''}`.trim()
  return {
    vaultId,
    name: `${item?.name ?? vaultId}`,
    description: `${item?.description ?? ''}`,
    fileAccessSmbEndpointId: `${item?.fileAccessSmbEndpointId ?? ''}`,
    fileAccessPointId: `${item?.fileAccessPointId ?? ''}`,
    fileAccessPointName: `${item?.fileAccessPointName ?? ''}`,
    pathRoot: `${item?.pathRoot ?? '/'}`,
    sourceType: `${item?.sourceType ?? ''}`,
    isDeletable: item?.isDeletable === true,
  }
}

function createIndexUpdateState(): IndexUpdateState {
  return {
    isRecursiveForDir: true,
    isUpdatingIndex: false,
    isTaskListLoading: false,
    isSearching: false,
    isClearingIndexData: false,
    taskMessageStatus: 'idle',
    taskMessageText: '',
    taskIds: [],
    taskIdSelected: '',
    taskIdsSelected: [],
    taskSearchText: '',
    taskItemsById: {},
    searchQueryText: '',
    searchMessageStatus: 'idle',
    searchMessageText: '',
    searchResultItems: [],
    clearMessageStatus: 'idle',
    clearMessageText: '',
    isPreviewOpen: false,
    isPreviewLoading: false,
    previewTitleText: '',
    previewPath: '',
    previewContentText: '',
    previewMessageStatus: 'idle',
    previewMessageText: '',
    isPreviewDecodeLossy: false,
  }
}

function createAssetSearchState(): AssetSearchState {
  return {
    assetQueryText: '',
    assetIds: [],
    assetObjIdSelected: '',
    assetItemsById: {},
    referenceItems: [],
    assetPageOffset: 0,
    assetPageLimit: 50,
    assetTotalValue: 0,
    isAssetMore: false,
    isAssetReferencedOnly: false,
    assetControlScrollLeft: 0,
    isAssetSearching: false,
    isReferenceLoading: false,
    assetMessageStatus: 'idle',
    assetMessageText: '',
    referenceMessageStatus: 'idle',
    referenceMessageText: '',
  }
}

function normalizeTaskItem(item: any): TaskItem {
  const taskId = `${item?.taskId ?? ''}`.trim()
  return {
    taskId,
    vaultId: `${item?.vaultId ?? ''}`,
    taskType: `${item?.taskType ?? ''}`,
    taskStatus: Number(item?.taskStatus ?? 0),
    taskStatusText: `${item?.taskStatusText ?? ''}`,
    taskInfo: typeof item?.taskInfo === 'object' && item.taskInfo ? item.taskInfo : {},
    createAt: `${item?.createAt ?? ''}`,
    createAtTimezone: Number(item?.createAtTimezone ?? 0),
    updateAt: `${item?.updateAt ?? ''}`,
    updateAtTimezone: Number(item?.updateAtTimezone ?? 0),
    startedAt: `${item?.startedAt ?? ''}`,
    startedAtTimezone: Number(item?.startedAtTimezone ?? 0),
    finishedAt: `${item?.finishedAt ?? ''}`,
    finishedAtTimezone: Number(item?.finishedAtTimezone ?? 0),
  }
}

function getTaskEventSeq(taskItem: TaskItem | null | undefined) {
  return Number(taskItem?.taskInfo?.taskEventSeq ?? 0)
}

function mergeTaskItemWithExisting(taskExisting: TaskItem | null | undefined, taskNext: TaskItem) {
  if (
    taskExisting
    && taskExisting.taskStatus === 1
    && taskNext.taskStatus === 1
    && getTaskEventSeq(taskExisting) > getTaskEventSeq(taskNext)
  ) {
    return {
      ...taskNext,
      taskInfo: {
        ...taskNext.taskInfo,
        ...taskExisting.taskInfo,
      },
    }
  }
  return taskNext
}

function normalizeSearchResultItem(item: any): SearchResultItem {
  const lineHitsRaw = Array.isArray(item?.lineHits) ? item.lineHits : []
  const lineHits = lineHitsRaw
    .map((lineHit: any) => ({
      lineNo: Number(lineHit?.lineNo ?? 0),
      text: `${lineHit?.text ?? ''}`,
      highlightText: `${lineHit?.highlightText ?? ''}`,
    }))
    .sort((lineHitA, lineHitB) => lineHitA.lineNo - lineHitB.lineNo)
  return {
    objId: `${item?.objId ?? ''}`,
    vaultId: `${item?.vaultId ?? ''}`,
    name: `${item?.name ?? ''}`,
    path: `${item?.path ?? ''}`,
    isDir: item?.isDir === true,
    isBinary: item?.isBinary === true,
    suffix: `${item?.suffix ?? ''}`,
    sizeBytes: Number(item?.sizeBytes ?? 0),
    referenceCount: Number(item?.referenceCount ?? 0),
    score: Number(item?.score ?? 0),
    highlight: typeof item?.highlight === 'object' && item.highlight ? item.highlight : {},
    lineHits,
  }
}

function normalizeAssetReferenceNoteItem(item: any): AssetReferenceNoteItem {
  const lineItemsRaw = Array.isArray(item?.lineItems) ? item.lineItems : []
  const lineItems = lineItemsRaw
    .map((lineItem: any) => ({
      lineNo: Number(lineItem?.lineNo ?? 0),
      lineText: `${lineItem?.lineText ?? ''}`,
      linkText: `${lineItem?.linkText ?? ''}`,
    }))
    .sort((lineItemA, lineItemB) => Number(lineItemA.lineNo ?? 0) - Number(lineItemB.lineNo ?? 0))
  return {
    objId: `${item?.objId ?? ''}`,
    vaultId: `${item?.vaultId ?? ''}`,
    name: `${item?.name ?? ''}`,
    path: `${item?.path ?? ''}`,
    lineItems,
  }
}

function buildVaultPathFromSmbPath(pathRoot: string, smbPath: string, isDirectory: boolean) {
  const root = normalizeSmbPath(pathRoot || '/')
  const full = normalizeSmbPath(smbPath || '/')
  if (full === root) {
    return '/'
  }
  const rootPrefix = root === '/' ? '/' : `${root}/`
  if (!full.startsWith(rootPrefix)) {
    return '/'
  }
  const relative = full.slice(rootPrefix.length)
  const segments = relative.split('/').filter(Boolean)
  if (segments.length === 0) {
    return '/'
  }
  const path = `/${segments.join('/')}`
  return isDirectory ? `${path}/` : path
}
