import { makeAutoObservable, runInAction } from 'mobx'
import { requestJsonWithAuth } from '../auth/requestAuth'

export type DatabaseItemData = {
  key: string
  label: string
  host: string
  port: number
  databaseName: string
  isConnected: boolean
  isInError: boolean
  isCurrent: boolean
  errorMessage: string
}

export type FileAccessSmbItemData = {
  key: string
  label: string
  baseUrl: string
  username: string
  isAuthTokenConfigured: boolean
  isPasswordConfigured: boolean
  isConnected: boolean
  isInError: boolean
  isCurrent: boolean
  errorMessage: string
}

export type ElasticsearchItemData = {
  key: string
  label: string
  url: string
  host: string
  port: number
  indexName: string
  isConnected: boolean
  isInError: boolean
  isCurrent: boolean
  errorMessage: string
}

export type EndpointMessageStatus = 'idle' | 'loading' | 'success' | 'error'

class ServiceStore {
  databaseItems: DatabaseItemData[] = []
  endpointKeyCurrent = ''
  searchTextDatabase = ''
  isDatabaseLoading = false
  isDatabaseSwitching = false
  isDatabaseTesting = false
  isDatabaseSchemaChecking = false
  isDatabaseReiniting = false
  testingDatabaseKey = ''
  endpointMessageStatusDatabase: EndpointMessageStatus = 'idle'
  loadFailureMessageDatabase = ''
  loadDatabasesRequestToken = 0

  elasticsearchItems: ElasticsearchItemData[] = []
  endpointKeyElasticsearchCurrent = ''
  isElasticsearchLoading = false
  isElasticsearchSwitching = false
  isElasticsearchTesting = false
  testingElasticsearchKey = ''
  endpointMessageStatusElasticsearch: EndpointMessageStatus = 'idle'
  loadFailureMessageElasticsearch = ''
  loadElasticsearchRequestToken = 0

  fileAccessSmbItems: FileAccessSmbItemData[] = []
  endpointKeyFileAccessSmbCurrent = ''
  isFileAccessSmbLoading = false
  isFileAccessSmbSwitching = false
  isFileAccessSmbTesting = false
  testingFileAccessSmbKey = ''
  endpointMessageStatusFileAccessSmb: EndpointMessageStatus = 'idle'
  loadFailureMessageFileAccessSmb = ''
  loadFileAccessSmbRequestToken = 0

  constructor() {
    makeAutoObservable(this, {}, { autoBind: true })
  }

  private setEndpointMessage(
    section: 'database' | 'elasticsearch' | 'fileAccessSmb',
    status: EndpointMessageStatus,
    messageText: string,
  ) {
    if (section === 'database') {
      this.endpointMessageStatusDatabase = status
      this.loadFailureMessageDatabase = messageText
      return
    }
    if (section === 'elasticsearch') {
      this.endpointMessageStatusElasticsearch = status
      this.loadFailureMessageElasticsearch = messageText
      return
    }
    this.endpointMessageStatusFileAccessSmb = status
    this.loadFailureMessageFileAccessSmb = messageText
  }

  dismissEndpointMessageDatabase() {
    runInAction(() => {
      this.setEndpointMessage('database', 'idle', '')
    })
  }

  dismissEndpointMessageElasticsearch() {
    runInAction(() => {
      this.setEndpointMessage('elasticsearch', 'idle', '')
    })
  }

  dismissEndpointMessageFileAccessSmb() {
    runInAction(() => {
      this.setEndpointMessage('fileAccessSmb', 'idle', '')
    })
  }

  private syncEndpointMessageFromCurrentItem(
    section: 'database' | 'elasticsearch' | 'fileAccessSmb',
    currentKey: string,
    items: Array<{ key: string, isInError: boolean, errorMessage: string }>,
  ) {
    const currentItem = items.find((item) => item.key === currentKey)
    if (currentItem?.isInError && currentItem.errorMessage) {
      this.setEndpointMessage(section, 'error', currentItem.errorMessage)
      return
    }
    this.setEndpointMessage(section, 'idle', '')
  }

  normalizeDatabaseItems(rawItems: unknown[] = [], currentKey = '') {
    return rawItems.map((entry: any) => {
      const key = `${entry?.key ?? ''}`
      const errorMessage = `${entry?.errorMessage ?? ''}`.trim()
      const isInError = entry?.isInError === true || Boolean(errorMessage)
      return {
        key,
        label: `${entry?.label ?? key}`,
        host: `${entry?.host ?? ''}`,
        port: Number(entry?.port ?? 0),
        databaseName: `${entry?.databaseName ?? entry?.database_name ?? ''}`,
        isConnected: entry?.isConnected === true,
        isInError,
        isCurrent: key === currentKey,
        errorMessage,
      } as DatabaseItemData
    })
  }

  get dbSwitcherData() {
    return {
      items: this.databaseItems,
      currentId: this.endpointKeyCurrent,
      searchText: this.searchTextDatabase,
      loadFailureMessage: this.loadFailureMessageDatabase,
    }
  }

  get dbSwitcherConfig() {
    return {
      isLoading: this.isDatabaseLoading,
      isSwitching: this.isDatabaseSwitching,
      isTesting: this.isDatabaseTesting,
      testingId: this.testingDatabaseKey,
    }
  }

  get databaseEndpointPanelItems() {
    return this.databaseItems.map((item) => ({
      key: item.key,
      label: item.label,
      keyValues: [
        { key: 'key', value: item.key },
        { key: 'host', value: item.host },
        { key: 'port', value: `${item.port}` },
        { key: 'name', value: item.databaseName },
        { key: 'status', value: item.isInError ? 'error' : item.isConnected ? 'ok' : 'unknown' },
      ],
      isConnected: item.isConnected,
      isInError: item.isInError,
      isCurrent: item.isCurrent,
      errorMessage: '',
    }))
  }

  get elasticsearchEndpointPanelItems() {
    return this.elasticsearchItems.map((item) => ({
      key: item.key,
      label: item.label,
      keyValues: [
        { key: 'key', value: item.key },
        { key: 'url', value: item.url },
        { key: 'index name', value: item.indexName },
        { key: 'status', value: item.isInError ? 'error' : item.isConnected ? 'ok' : 'unknown' },
      ],
      isConnected: item.isConnected,
      isInError: item.isInError,
      isCurrent: item.isCurrent,
      errorMessage: '',
    }))
  }

  get fileAccessSmbEndpointPanelItems() {
    return this.fileAccessSmbItems.map((item) => ({
      key: item.key,
      label: item.label,
      keyValues: [
        { key: 'key', value: item.key },
        { key: 'url', value: item.baseUrl },
        { key: 'username', value: item.username || '-' },
        { key: 'status', value: item.isInError ? 'error' : item.isConnected ? 'ok' : 'unknown' },
      ],
      isConnected: item.isConnected,
      isInError: item.isInError,
      isCurrent: item.isCurrent,
      errorMessage: '',
    }))
  }

  normalizeElasticsearchItems(rawItems: unknown[] = [], currentKey = '') {
    return rawItems.map((entry: any) => {
      const key = `${entry?.key ?? ''}`
      const errorMessage = `${entry?.errorMessage ?? ''}`.trim()
      const isInError = entry?.isInError === true || Boolean(errorMessage)
      return {
        key,
        label: `${entry?.label ?? key}`,
        url: `${entry?.url ?? ''}`,
        host: `${entry?.host ?? ''}`,
        port: Number(entry?.port ?? 0),
        indexName: `${entry?.indexName ?? entry?.index_name ?? ''}`,
        isConnected: entry?.isConnected === true,
        isInError,
        isCurrent: key === currentKey,
        errorMessage,
      } as ElasticsearchItemData
    })
  }

  normalizeFileAccessSmbItems(rawItems: unknown[] = [], currentKey = '') {
    return rawItems.map((entry: any) => {
      const key = `${entry?.key ?? ''}`
      const errorMessage = `${entry?.errorMessage ?? ''}`.trim()
      const isInError = entry?.isInError === true || Boolean(errorMessage)
      return {
        key,
        label: `${entry?.label ?? key}`,
        baseUrl: `${entry?.baseUrl ?? entry?.base_url ?? ''}`,
        username: `${entry?.username ?? ''}`,
        isAuthTokenConfigured: entry?.isAuthTokenConfigured === true,
        isPasswordConfigured: entry?.isPasswordConfigured === true,
        isConnected: entry?.isConnected === true,
        isInError,
        isCurrent: key === currentKey,
        errorMessage,
      } as FileAccessSmbItemData
    })
  }

  setSearchTextDatabase(searchText: string) {
    this.searchTextDatabase = `${searchText ?? ''}`
  }

  async requestLoadDatabases(isForceRefresh = false) {
    if (this.isDatabaseLoading && !isForceRefresh) return { ok: false }
    const requestToken = this.loadDatabasesRequestToken + 1
    this.loadDatabasesRequestToken = requestToken
    runInAction(() => {
      this.isDatabaseLoading = true
      this.setEndpointMessage('database', 'loading', 'loading database endpoints')
    })
    try {
      const result = await requestJsonWithAuth('/database/presets', { method: 'POST', body: JSON.stringify({}) })
      if (result.code !== 0) {
        if (requestToken !== this.loadDatabasesRequestToken) return { ok: false }
        runInAction(() => {
          this.setEndpointMessage('database', 'error', result.message || 'failed to load databases')
        })
        return { ok: false }
      }
      const currentKey = `${result.data?.endpointKeyCurrent ?? ''}`
      const databaseItemsRaw = Array.isArray(result.data?.databaseItems) ? result.data.databaseItems : []
      if (requestToken !== this.loadDatabasesRequestToken) return { ok: false }
      runInAction(() => {
        this.endpointKeyCurrent = currentKey
        this.databaseItems = this.normalizeDatabaseItems(databaseItemsRaw, currentKey)
        this.syncEndpointMessageFromCurrentItem('database', currentKey, this.databaseItems)
      })
      return { ok: true }
    } finally {
      if (requestToken !== this.loadDatabasesRequestToken) return { ok: false }
      runInAction(() => {
        this.isDatabaseLoading = false
      })
    }
  }

  async requestTestDatabase(databaseKey: string) {
    if (!databaseKey) return { ok: false }
    if (this.isDatabaseTesting) return { ok: false }
    runInAction(() => {
      this.isDatabaseTesting = true
      this.testingDatabaseKey = databaseKey
      this.setEndpointMessage('database', 'loading', `testing database: ${databaseKey}`)
    })
    try {
      const result = await requestJsonWithAuth(
        '/database/test',
        {
          method: 'POST',
          body: JSON.stringify({ databaseKey }),
        },
      )
      const databaseItemRaw = result.data?.databaseItem
      if (!databaseItemRaw) {
        runInAction(() => {
          this.setEndpointMessage('database', 'error', 'invalid database test response')
        })
        return { ok: false, message: 'invalid database test response' }
      }
      const testedItem = this.normalizeDatabaseItems([databaseItemRaw], this.endpointKeyCurrent)[0]
      const isTestOk = result.code === 0 && !testedItem.isInError
      const messageText = isTestOk
        ? `database url: ${testedItem.host}:${testedItem.port} name: ${testedItem.databaseName}`
        : testedItem.errorMessage || result.message || 'database test failed'
      runInAction(() => {
        this.databaseItems = this.databaseItems.map((item) => {
          if (item.key !== testedItem.key) return item
          return { ...item, ...testedItem }
        })
        this.setEndpointMessage('database', isTestOk ? 'success' : 'error', messageText)
      })
      return { ok: isTestOk, message: messageText }
    } finally {
      runInAction(() => {
        this.isDatabaseTesting = false
        this.testingDatabaseKey = ''
      })
    }
  }

  async requestSwitchDatabase(databaseKey: string) {
    if (!databaseKey) return { ok: false }
    if (this.isDatabaseSwitching) {
      return { ok: false, isBusy: true, message: 'switch in progress' }
    }
    runInAction(() => {
      this.isDatabaseSwitching = true
      this.setEndpointMessage('database', 'loading', `switching database: ${databaseKey}`)
    })
    try {
      const result = await requestJsonWithAuth(
        '/database/switch',
        {
          method: 'POST',
          body: JSON.stringify({ databaseKey }),
        },
      )
      const isSwitchOk = result.code === 0
      const message = result.message
      const nextCurrentKey = `${result.data?.endpointKeyCurrent ?? ''}`.trim()
      const switchDatabaseItemRaw = result.data?.databaseItem ?? null
      const switchDatabaseItem = switchDatabaseItemRaw
        ? this.normalizeDatabaseItems([switchDatabaseItemRaw], nextCurrentKey || this.endpointKeyCurrent)[0]
        : null
      runInAction(() => {
        if (nextCurrentKey) {
          this.endpointKeyCurrent = nextCurrentKey
          this.databaseItems = this.databaseItems.map((item) => ({
            ...item,
            isCurrent: item.key === nextCurrentKey,
          }))
        }
        if (switchDatabaseItem?.key) {
          let isItemUpdated = false
          this.databaseItems = this.databaseItems.map((item) => {
            if (item.key !== switchDatabaseItem.key) return item
            isItemUpdated = true
            return {
              ...item,
              ...switchDatabaseItem,
              isCurrent: item.key === (nextCurrentKey || this.endpointKeyCurrent),
            }
          })
          if (!isItemUpdated) {
            this.databaseItems = [
              ...this.databaseItems,
              {
                ...switchDatabaseItem,
                isCurrent: switchDatabaseItem.key === (nextCurrentKey || this.endpointKeyCurrent),
              },
            ]
          }
        }
        this.setEndpointMessage(
          'database',
          isSwitchOk ? 'success' : 'error',
          isSwitchOk ? `switched to ${nextCurrentKey || databaseKey}` : message || 'failed to switch database',
        )
      })
      return { ok: isSwitchOk, message }
    } finally {
      runInAction(() => {
        this.isDatabaseSwitching = false
      })
    }
  }

  async requestCheckDatabaseSchema() {
    if (this.isDatabaseSchemaChecking) {
      return {
        isSuccess: false,
        messageText: 'schema check in progress',
        failedTableCheckItems: [] as Record<string, unknown>[],
        issueTextList: [] as string[],
      }
    }
    runInAction(() => {
      this.isDatabaseSchemaChecking = true
    })
    try {
      const result = await requestJsonWithAuth(
        '/database/check',
        {
          method: 'POST',
          body: JSON.stringify({}),
        },
      )
      const data = result.data || {}
      const failedTableCheckItems = Array.isArray(data.failedTableCheckItems) ? data.failedTableCheckItems : []
      const issueTextList = Array.isArray(data.issueTextList)
        ? data.issueTextList.map((item) => String(item || '').trim()).filter((item) => item)
        : failedTableCheckItems.map((item: Record<string, unknown>) => {
          const tableName = String(item?.tableName || '')
          const isTableFound = item?.isTableFound === true
          const missingColumnNames = Array.isArray(item?.missingColumnNames) ? item.missingColumnNames : []
          if (!isTableFound) {
            return `${tableName}: table not found`
          }
          if (missingColumnNames.length > 0) {
            return `${tableName}: missing columns [${missingColumnNames.join(', ')}]`
          }
          return `${tableName}: unknown issue`
        })
      const fallbackMessageText = issueTextList.length > 0
        ? `database schema check failed: ${issueTextList.join(' | ')}`
        : 'database schema check failed'
      const isSuccess = result.code === 0 && data.isSchemaOk === true
      return {
        isSuccess,
        messageText: isSuccess
          ? String(data.messageText || result.message || 'database schema ok')
          : String(data.messageText || result.message || fallbackMessageText),
        failedTableCheckItems,
        issueTextList,
      }
    } catch (error: unknown) {
      return {
        isSuccess: false,
        messageText: String(error),
        failedTableCheckItems: [] as Record<string, unknown>[],
        issueTextList: [] as string[],
      }
    } finally {
      runInAction(() => {
        this.isDatabaseSchemaChecking = false
      })
    }
  }

  async requestReinitDatabase() {
    if (this.isDatabaseReiniting) {
      return {
        isSuccess: false,
        messageText: 're-init in progress',
        isInitDbSuccess: false,
      }
    }
    runInAction(() => {
      this.isDatabaseReiniting = true
    })
    try {
      const result = await requestJsonWithAuth(
        '/database/reinit',
        {
          method: 'POST',
          body: JSON.stringify({}),
        },
      )
      const data = result.data || {}
      const isSuccess = result.code === 0
      return {
        isSuccess,
        messageText: String(data.messageText || result.message || ''),
        isInitDbSuccess: data.isInitDbSuccess === true,
      }
    } catch (error: unknown) {
      return {
        isSuccess: false,
        messageText: String(error),
        isInitDbSuccess: false,
      }
    } finally {
      runInAction(() => {
        this.isDatabaseReiniting = false
      })
    }
  }

  async onDbSwitcherEvent(eventType: string, eventData: Record<string, unknown> = {}) {
    if (eventType === 'openDropdown' || eventType === 'refresh') {
      await this.requestLoadDatabases(true)
      return { ok: true }
    }
    if (eventType === 'searchChange') {
      this.setSearchTextDatabase(`${eventData.searchText ?? ''}`)
      return { ok: true }
    }
    if (eventType === 'test') {
      return this.requestTestDatabase(`${eventData.id ?? ''}`)
    }
    if (eventType === 'switch') {
      return this.requestSwitchDatabase(`${eventData.id ?? ''}`)
    }
    return { ok: true }
  }

  async requestLoadElasticsearch(isForceRefresh = false) {
    if (this.isElasticsearchLoading && !isForceRefresh) return { ok: false }
    const requestToken = this.loadElasticsearchRequestToken + 1
    this.loadElasticsearchRequestToken = requestToken
    runInAction(() => {
      this.isElasticsearchLoading = true
      this.setEndpointMessage('elasticsearch', 'loading', 'loading elasticsearch endpoints')
    })
    try {
      const result = await requestJsonWithAuth('/elasticsearch/presets', { method: 'POST', body: JSON.stringify({}) })
      if (result.code !== 0) {
        if (requestToken !== this.loadElasticsearchRequestToken) return { ok: false }
        runInAction(() => {
          this.setEndpointMessage('elasticsearch', 'error', result.message || 'failed to load elasticsearch endpoints')
        })
        return { ok: false }
      }
      const currentKey = `${result.data?.endpointKeyCurrent ?? ''}`
      const itemsRaw = Array.isArray(result.data?.endpointItems) ? result.data.endpointItems : []
      if (requestToken !== this.loadElasticsearchRequestToken) return { ok: false }
      runInAction(() => {
        this.endpointKeyElasticsearchCurrent = currentKey
        this.elasticsearchItems = this.normalizeElasticsearchItems(itemsRaw, currentKey)
        this.syncEndpointMessageFromCurrentItem('elasticsearch', currentKey, this.elasticsearchItems)
      })
      return { ok: true }
    } finally {
      if (requestToken !== this.loadElasticsearchRequestToken) return { ok: false }
      runInAction(() => {
        this.isElasticsearchLoading = false
      })
    }
  }

  async requestTestElasticsearch(endpointKey: string) {
    if (!endpointKey || this.isElasticsearchTesting) return { ok: false }
    runInAction(() => {
      this.isElasticsearchTesting = true
      this.testingElasticsearchKey = endpointKey
      this.setEndpointMessage('elasticsearch', 'loading', `testing elasticsearch: ${endpointKey}`)
    })
    try {
      const result = await requestJsonWithAuth(
        '/elasticsearch/test',
        { method: 'POST', body: JSON.stringify({ endpointKey }) },
      )
      const itemRaw = result.data?.endpointItem
      if (!itemRaw) {
        runInAction(() => {
          this.setEndpointMessage('elasticsearch', 'error', 'invalid elasticsearch test response')
        })
        return { ok: false, message: 'invalid elasticsearch test response' }
      }
      const testedItem = this.normalizeElasticsearchItems([itemRaw], this.endpointKeyElasticsearchCurrent)[0]
      const isTestOk = result.code === 0 && !testedItem.isInError
      const messageText = isTestOk
        ? `elasticsearch url: ${testedItem.url} index name: ${testedItem.indexName}`
        : testedItem.errorMessage || result.message || 'elasticsearch test failed'
      runInAction(() => {
        this.elasticsearchItems = this.elasticsearchItems.map((item) => (
          item.key === testedItem.key ? { ...item, ...testedItem } : item
        ))
        this.setEndpointMessage('elasticsearch', isTestOk ? 'success' : 'error', messageText)
      })
      return { ok: isTestOk, message: messageText }
    } finally {
      runInAction(() => {
        this.isElasticsearchTesting = false
        this.testingElasticsearchKey = ''
      })
    }
  }

  async requestSwitchElasticsearch(endpointKey: string) {
    if (!endpointKey || this.isElasticsearchSwitching) {
      return { ok: false, isBusy: true, message: 'switch in progress' }
    }
    runInAction(() => {
      this.isElasticsearchSwitching = true
      this.setEndpointMessage('elasticsearch', 'loading', `switching elasticsearch: ${endpointKey}`)
    })
    try {
      const result = await requestJsonWithAuth(
        '/elasticsearch/switch',
        { method: 'POST', body: JSON.stringify({ endpointKey }) },
      )
      const isSwitchOk = result.code === 0
      const nextCurrentKey = `${result.data?.endpointKeyCurrent ?? ''}`.trim()
      const switchItemRaw = result.data?.endpointItem ?? null
      const switchItem = switchItemRaw
        ? this.normalizeElasticsearchItems([switchItemRaw], nextCurrentKey || this.endpointKeyElasticsearchCurrent)[0]
        : null
      runInAction(() => {
        if (nextCurrentKey) {
          this.endpointKeyElasticsearchCurrent = nextCurrentKey
          this.elasticsearchItems = this.elasticsearchItems.map((item) => ({
            ...item,
            isCurrent: item.key === nextCurrentKey,
          }))
        }
        if (switchItem?.key) {
          this.elasticsearchItems = this.elasticsearchItems.map((item) => (
            item.key === switchItem.key ? { ...switchItem, isCurrent: item.key === (nextCurrentKey || this.endpointKeyElasticsearchCurrent) } : item
          ))
        }
        this.setEndpointMessage(
          'elasticsearch',
          isSwitchOk ? 'success' : 'error',
          isSwitchOk ? `switched to ${nextCurrentKey || endpointKey}` : result.message || 'failed to switch elasticsearch endpoint',
        )
      })
      return { ok: isSwitchOk, message: result.message }
    } finally {
      runInAction(() => {
        this.isElasticsearchSwitching = false
      })
    }
  }

  async requestLoadFileAccessSmb(isForceRefresh = false) {
    if (this.isFileAccessSmbLoading && !isForceRefresh) return { ok: false }
    const requestToken = this.loadFileAccessSmbRequestToken + 1
    this.loadFileAccessSmbRequestToken = requestToken
    runInAction(() => {
      this.isFileAccessSmbLoading = true
      this.setEndpointMessage('fileAccessSmb', 'loading', 'loading file-access-smb endpoints')
    })
    try {
      const result = await requestJsonWithAuth('/file-access-smb/presets', { method: 'POST', body: JSON.stringify({}) })
      if (result.code !== 0) {
        if (requestToken !== this.loadFileAccessSmbRequestToken) return { ok: false }
        runInAction(() => {
          this.setEndpointMessage('fileAccessSmb', 'error', result.message || 'failed to load file-access-smb endpoints')
        })
        return { ok: false }
      }
      const currentKey = `${result.data?.endpointKeyCurrent ?? ''}`
      const itemsRaw = Array.isArray(result.data?.endpointItems) ? result.data.endpointItems : []
      if (requestToken !== this.loadFileAccessSmbRequestToken) return { ok: false }
      runInAction(() => {
        this.endpointKeyFileAccessSmbCurrent = currentKey
        this.fileAccessSmbItems = this.normalizeFileAccessSmbItems(itemsRaw, currentKey)
        this.syncEndpointMessageFromCurrentItem('fileAccessSmb', currentKey, this.fileAccessSmbItems)
      })
      return { ok: true }
    } finally {
      if (requestToken !== this.loadFileAccessSmbRequestToken) return { ok: false }
      runInAction(() => {
        this.isFileAccessSmbLoading = false
      })
    }
  }

  async requestTestFileAccessSmb(endpointKey: string) {
    if (!endpointKey || this.isFileAccessSmbTesting) return { ok: false }
    runInAction(() => {
      this.isFileAccessSmbTesting = true
      this.testingFileAccessSmbKey = endpointKey
      this.setEndpointMessage('fileAccessSmb', 'loading', `testing file-access-smb: ${endpointKey}`)
    })
    try {
      const result = await requestJsonWithAuth(
        '/file-access-smb/test',
        { method: 'POST', body: JSON.stringify({ endpointKey }) },
      )
      const itemRaw = result.data?.endpointItem
      if (!itemRaw) {
        runInAction(() => {
          this.setEndpointMessage('fileAccessSmb', 'error', 'invalid file-access-smb test response')
        })
        return { ok: false, message: 'invalid file-access-smb test response' }
      }
      const testedItem = this.normalizeFileAccessSmbItems([itemRaw], this.endpointKeyFileAccessSmbCurrent)[0]
      const isTestOk = result.code === 0 && !testedItem.isInError
      const messageText = isTestOk
        ? `service url: ${testedItem.baseUrl}`
        : testedItem.errorMessage || result.message || 'file-access-smb test failed'
      runInAction(() => {
        this.fileAccessSmbItems = this.fileAccessSmbItems.map((item) => (
          item.key === testedItem.key ? { ...item, ...testedItem } : item
        ))
        this.setEndpointMessage('fileAccessSmb', isTestOk ? 'success' : 'error', messageText)
      })
      return { ok: isTestOk, message: messageText }
    } finally {
      runInAction(() => {
        this.isFileAccessSmbTesting = false
        this.testingFileAccessSmbKey = ''
      })
    }
  }

  async requestSwitchFileAccessSmb(endpointKey: string) {
    if (!endpointKey || this.isFileAccessSmbSwitching) {
      return { ok: false, isBusy: true, message: 'switch in progress' }
    }
    runInAction(() => {
      this.isFileAccessSmbSwitching = true
      this.setEndpointMessage('fileAccessSmb', 'loading', `switching file-access-smb: ${endpointKey}`)
    })
    try {
      const result = await requestJsonWithAuth(
        '/file-access-smb/switch',
        { method: 'POST', body: JSON.stringify({ endpointKey }) },
      )
      const isSwitchOk = result.code === 0
      const nextCurrentKey = `${result.data?.endpointKeyCurrent ?? ''}`.trim()
      const switchItemRaw = result.data?.endpointItem ?? null
      const switchItem = switchItemRaw
        ? this.normalizeFileAccessSmbItems([switchItemRaw], nextCurrentKey || this.endpointKeyFileAccessSmbCurrent)[0]
        : null
      runInAction(() => {
        if (nextCurrentKey) {
          this.endpointKeyFileAccessSmbCurrent = nextCurrentKey
          this.fileAccessSmbItems = this.fileAccessSmbItems.map((item) => ({
            ...item,
            isCurrent: item.key === nextCurrentKey,
          }))
        }
        if (switchItem?.key) {
          this.fileAccessSmbItems = this.fileAccessSmbItems.map((item) => (
            item.key === switchItem.key ? { ...switchItem, isCurrent: item.key === (nextCurrentKey || this.endpointKeyFileAccessSmbCurrent) } : item
          ))
        }
        this.setEndpointMessage(
          'fileAccessSmb',
          isSwitchOk ? 'success' : 'error',
          isSwitchOk ? `switched to ${nextCurrentKey || endpointKey}` : result.message || 'failed to switch file-access-smb endpoint',
        )
      })
      return { ok: isSwitchOk, message: result.message }
    } finally {
      runInAction(() => {
        this.isFileAccessSmbSwitching = false
      })
    }
  }

  async requestLoadAllServiceEndpoints(isForceRefresh = false) {
    await Promise.all([
      this.requestLoadDatabases(isForceRefresh),
      this.requestLoadElasticsearch(isForceRefresh),
      this.requestLoadFileAccessSmb(isForceRefresh),
    ])
  }
}

export const serviceStore = new ServiceStore()
