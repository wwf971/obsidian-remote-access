import { useEffect } from 'react'
import { observer } from 'mobx-react-lite'
import { MessageBar } from '@wwf971/react-comp-misc'
import { SmbFolderExplorer, SmbMarkdownTextEditor } from '@wwf971/file-access-smb'
import ObjSearch from '../comp-custom/ObjSearch'
import TaskProgressPanel from '../comp-custom/TaskProgressPanel'
import { buildMessageBarItems } from '../comp-custom/messageBarItems'
import { getObsidianAccessPointSourceLabel, vaultStore } from '../store/vaultStore'
import './2b-index-update-search.css'

type IndexUpdateSearchTestProps = {
  testKey: string
  titleText: string
  descriptionText: string
  taskTitleText: string
  searchTitleText: string
}

const IndexUpdateSearchTest = observer(({
  testKey,
  titleText,
  descriptionText,
  taskTitleText,
  searchTitleText,
}: IndexUpdateSearchTestProps) => {
  const testState = vaultStore.getTestState(testKey)
  const accessPoints = vaultStore.obsidianAccessPointItems
  const itemSelected = vaultStore.accessPointSelected
  const stateIndex = itemSelected ? vaultStore.getIndexUpdateState(itemSelected.vaultId) : null
  const rootCheckState = itemSelected ? vaultStore.getRootCheckState(itemSelected.vaultId) : null
  const targetsSelected = itemSelected ? vaultStore.getIndexTargetsSelected(itemSelected.vaultId) : []
  const targetCurrentFolder = itemSelected ? vaultStore.getIndexTargetCurrentFolder(itemSelected.vaultId) : null
  const taskItems = stateIndex ? stateIndex.taskIds.map((taskId) => stateIndex.taskItemsById[taskId]).filter(Boolean) : []
  const isBusy = testState.isInitializing || testState.isLoadingAccessPoints || testState.isCheckingRoot
  const isTaskRunning = taskItems.some((taskItem) => taskItem.taskStatus === 1)

  useEffect(() => {
    if (!itemSelected?.vaultId) {
      return
    }
    void vaultStore.requestRefreshTaskList(itemSelected.vaultId, { isSilent: true })
    const timerId = window.setInterval(() => {
      void vaultStore.requestRefreshTaskList(itemSelected.vaultId, { isSilent: true })
    }, isTaskRunning || stateIndex?.isUpdatingIndex ? 2500 : 6000)
    return () => {
      window.clearInterval(timerId)
    }
  }, [itemSelected?.vaultId, isTaskRunning, stateIndex?.isUpdatingIndex])

  return (
    <div className="test-item-index-update-root">
      <div className="ui-page-head">
        <div className="ui-page-title">{titleText}</div>
        <div className="ui-page-desc">{descriptionText}</div>
      </div>

      <div className="ui-control-btn-group test-item-index-update-toolbar">
        <button
          type="button"
          className="ui-control-btn"
          disabled={isBusy}
          onClick={() => {
            void vaultStore.requestLoadObsidianAccessPoints(testKey)
          }}
        >
          Refresh Access Points
        </button>
        <div className="test-item-index-update-toolbar-text">
          {testState.isInitializing || testState.isLoadingAccessPoints ? 'loading access points' : testState.messageText || 'ready'}
        </div>
      </div>

      <div className="test-item-index-update-section">
        <div className="ui-area-title">1. access point</div>
        <div className="test-item-index-update-access-list">
          {accessPoints.length === 0 ? (
            <div className="test-item-index-update-empty">no access point configured</div>
          ) : accessPoints.map((item) => {
            const isSelected = item.vaultId === vaultStore.vaultIdSelected
            return (
              <button
                key={item.vaultId}
                type="button"
                className={`test-item-index-update-access-btn ${isSelected ? 'is-selected' : ''}`}
                onClick={() => {
                  vaultStore.setVaultIdSelected(item.vaultId)
                }}
              >
                <span className="test-item-index-update-access-name">{item.name}</span>
                <span className="test-item-index-update-access-meta">
                  [{getObsidianAccessPointSourceLabel(item)}] root: {item.pathRoot}
                </span>
              </button>
            )
          })}
        </div>
      </div>

      <hr className="ui-divider" />

      <div className="test-item-index-update-section">
        <div className="ui-area-title">2. file or folder</div>
        {!itemSelected ? (
          <div className="test-item-index-update-empty">select an access point</div>
        ) : (
          <>
            <div className="test-item-index-update-detail">
              <div className="test-item-index-update-detail-title">{itemSelected.name}</div>
              <div className="test-item-index-update-detail-line">root folder: {itemSelected.pathRoot}</div>
              <div className="test-item-index-update-detail-line">
                update target: {targetsSelected.length > 0 ? formatTargetText(targetsSelected) : formatCurrentFolderTargetText(targetCurrentFolder)}
              </div>
            </div>
            <div className="ui-control-btn-group test-item-index-update-line">
              <button
                type="button"
                className="ui-control-btn"
                disabled={isBusy}
                onClick={() => {
                  void vaultStore.requestCheckRoot(itemSelected.vaultId, testKey)
                }}
              >
                Load Root Folder
              </button>
              <span className={`test-item-index-update-status status-${rootCheckState?.status || 'idle'}`}>
                {rootCheckState?.messageText || 'root not loaded'}
              </span>
            </div>
            {rootCheckState?.status === 'success' ? (
              <SmbFolderExplorer
                store={vaultStore}
                data={{
                  accessPointId: itemSelected.vaultId,
                  titleText: 'vault files',
                  controlContent: (
                    <>
                      <button
                        type="button"
                        className="ui-control-btn"
                        disabled={stateIndex?.isUpdatingIndex}
                        onClick={() => {
                          void vaultStore.requestUpdateIndexSelected(itemSelected.vaultId)
                        }}
                      >
                        Update
                      </button>
                      <button
                        type="button"
                        className="ui-control-btn"
                        disabled={stateIndex?.isUpdatingIndex}
                        onClick={() => {
                          void vaultStore.requestUpdateIndexSelected(itemSelected.vaultId, { isForceRecreate: true })
                        }}
                      >
                        Recreate
                      </button>
                      <button
                        type="button"
                        className={`test-item-index-update-check-btn ${stateIndex?.isIndexPathOnly ? 'is-checked' : ''}`}
                        disabled={stateIndex?.isUpdatingIndex}
                        onClick={() => {
                          vaultStore.setIndexUpdateIsPathOnly(itemSelected.vaultId, stateIndex?.isIndexPathOnly !== true)
                        }}
                      >
                        <span className="test-item-index-update-check-box" />
                        <span>Path Only</span>
                      </button>
                      <button
                        type="button"
                        className="ui-control-btn"
                        disabled={stateIndex?.isUpdatingIndex}
                        onClick={() => {
                          vaultStore.setIndexUpdateIsRecursiveForDir(itemSelected.vaultId, !stateIndex?.isRecursiveForDir)
                        }}
                      >
                        Folder Recursive: {stateIndex?.isRecursiveForDir ? 'Yes' : 'No'}
                      </button>
                    </>
                  ),
                }}
                config={{
                  bodyHeight: 300,
                  pathRoot: itemSelected.pathRoot,
                }}
              />
            ) : null}
          </>
        )}
      </div>

      <hr className="ui-divider" />

      <div className="test-item-index-update-section">
        <TaskProgressPanel
          data={{
            titleText: taskTitleText,
            messageStatus: stateIndex?.taskMessageStatus || 'idle',
            messageText: stateIndex?.taskMessageText || '',
            taskItems,
            taskIdSelected: stateIndex?.taskIdSelected || '',
            taskIdsSelected: stateIndex?.taskIdsSelected || [],
            taskSearchText: stateIndex?.taskSearchText || '',
          }}
          config={{
            isLoading: stateIndex?.isTaskListLoading === true,
          }}
          onEvent={(eventType, eventData) => {
            if (eventType === 'refreshRequest' && itemSelected) {
              void vaultStore.requestRefreshTaskList(itemSelected.vaultId, { isSilent: false })
            }
            if (eventType === 'taskSelect' && itemSelected) {
              vaultStore.setTaskIdSelected(itemSelected.vaultId, `${eventData?.taskId ?? ''}`)
            }
            if (eventType === 'taskSelectionChange' && itemSelected) {
              vaultStore.setTaskIdsSelected(itemSelected.vaultId, eventData?.taskIds as string[] || [])
            }
            if (eventType === 'searchTextChange' && itemSelected) {
              vaultStore.setTaskSearchText(itemSelected.vaultId, `${eventData?.searchText ?? ''}`)
            }
            if (eventType === 'deleteRequest' && itemSelected) {
              const taskIds = Array.isArray(eventData?.taskIds) ? eventData.taskIds as string[] : [`${eventData?.taskId ?? ''}`]
              void vaultStore.requestDeleteTasks(itemSelected.vaultId, taskIds)
            }
            if (eventType === 'dismissMessageRequest' && itemSelected) {
              vaultStore.dismissIndexTaskMessage(itemSelected.vaultId)
            }
          }}
        />
      </div>

      <hr className="ui-divider" />

      <div className="test-item-index-update-section">
        <div className="ui-area-title">4. clear test data</div>
        <div className="ui-control-btn-group test-item-index-update-line">
          <button
            type="button"
            className="ui-control-btn is-danger"
            disabled={!itemSelected || stateIndex?.isClearingIndexData}
            onClick={() => {
              if (itemSelected) {
                void vaultStore.requestClearIndexData(itemSelected.vaultId)
              }
            }}
          >
            Clear Database And Index
          </button>
          <button
            type="button"
            className="ui-control-btn is-danger"
            disabled={!itemSelected || stateIndex?.isClearingIndexData}
            onClick={() => {
              if (itemSelected) {
                void vaultStore.requestReinitDatabaseAndIndex(itemSelected.vaultId)
              }
            }}
          >
            Re-initialize Database And Index
          </button>
          <MessageBar
            data={{
              messageState: {
                status: stateIndex?.clearMessageStatus || 'idle',
                messageText: stateIndex?.clearMessageText || '',
              },
              idleText: 'clear or re-initialize database/index data for selected vault',
              contentItems: buildMessageBarItems(
                stateIndex?.clearMessageText || '',
                'clear or re-initialize database/index data for selected vault',
              ),
            }}
            config={{
              isBusy: stateIndex?.isClearingIndexData === true,
              isOneLine: true,
              isPersistent: true,
            }}
            onEvent={(eventType) => {
              if (eventType === 'dismissMessageRequest' && itemSelected) {
                vaultStore.dismissIndexClearMessage(itemSelected.vaultId)
              }
            }}
          />
        </div>
      </div>

      <hr className="ui-divider" />

      <div className="test-item-index-update-section">
        <ObjSearch
          data={{
            titleText: searchTitleText,
            queryText: stateIndex?.searchQueryText || '',
            messageStatus: stateIndex?.searchMessageStatus || 'idle',
            messageText: stateIndex?.searchMessageText || '',
            resultItems: stateIndex?.searchResultItems || [],
          }}
          config={{
            isSearching: stateIndex?.isSearching === true,
          }}
          onEvent={(eventType, eventData) => {
            if (!itemSelected) {
              return
            }
            if (eventType === 'queryChange') {
              vaultStore.setIndexSearchQueryText(itemSelected.vaultId, `${eventData?.queryText ?? ''}`)
            }
            if (eventType === 'searchRequest') {
              void vaultStore.requestSearchIndex(itemSelected.vaultId)
            }
            if (eventType === 'dismissMessageRequest') {
              vaultStore.dismissIndexSearchMessage(itemSelected.vaultId)
            }
            if (eventType === 'previewRequest') {
              void vaultStore.requestOpenSearchResultPreview(itemSelected.vaultId, eventData?.resultItem as any)
            }
          }}
        />
      </div>
      {itemSelected && stateIndex?.isPreviewOpen ? (
        <div className="test-item-index-update-preview-overlay">
          <div className="test-item-index-update-preview-popup">
            <SmbMarkdownTextEditor
              data={{
                titleText: stateIndex.previewTitleText,
                subtitleText: stateIndex.previewPath,
                contentText: stateIndex.previewContentText,
                messageState: {
                  status: stateIndex.previewMessageStatus === 'idle' ? 'info' : stateIndex.previewMessageStatus,
                  messageText: stateIndex.previewMessageText,
                },
              }}
              config={{
                isReadOnly: true,
                isBusy: stateIndex.isPreviewLoading,
                isMarkdown: isMarkdownPath(stateIndex.previewPath),
                isPreviewVisible: true,
                isCloseVisible: true,
                height: '70vh',
              }}
              onEvent={(eventType) => {
                if (eventType === 'closeRequest') {
                  vaultStore.closeIndexPreview(itemSelected.vaultId)
                }
                if (eventType === 'dismissMessageRequest') {
                  vaultStore.dismissIndexPreviewMessage(itemSelected.vaultId)
                }
              }}
            />
          </div>
        </div>
      ) : null}
    </div>
  )
})

function formatTargetText(targets: Array<{ vaultPath: string, isDirectory: boolean }>) {
  if (targets.length === 1) {
    const target = targets[0]
    return `${target.vaultPath} (${target.isDirectory ? 'folder' : 'file'})`
  }
  const countFolder = targets.filter((target) => target.isDirectory).length
  const countFile = targets.length - countFolder
  return `${targets.length} item(s): ${countFile} file(s), ${countFolder} folder(s)`
}

function formatCurrentFolderTargetText(target: { vaultPath: string } | null) {
  return target ? `${target.vaultPath} (current folder)` : 'current folder'
}

function isMarkdownPath(path: string) {
  return /\.(md|markdown)$/i.test(`${path || ''}`)
}

export default IndexUpdateSearchTest
