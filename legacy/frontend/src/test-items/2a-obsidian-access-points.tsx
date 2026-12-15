import { useEffect } from 'react'
import { observer } from 'mobx-react-lite'
import { SmbFolderExplorer } from '@wwf971/file-access-smb'
import TaskProgressPanel from '../comp-custom/TaskProgressPanel'
import { getObsidianAccessPointSourceLabel, vaultStore } from '../store/vaultStore'
import './2a-obsidian-access-points.css'

const TestObsidianAccessPoints = observer(() => {
  const testState = vaultStore.getTestState('2a')
  const accessPoints = vaultStore.obsidianAccessPointItems
  const selectedItem = vaultStore.accessPointSelected
  const rootCheckState = selectedItem ? vaultStore.getRootCheckState(selectedItem.vaultId) : null
  const stateIndex = selectedItem ? vaultStore.getIndexUpdateState(selectedItem.vaultId) : null
  const taskItems = stateIndex ? stateIndex.taskIds.map((taskId) => stateIndex.taskItemsById[taskId]).filter(Boolean) : []
  const isBusy = testState.isInitializing || testState.isLoadingAccessPoints || testState.isCheckingRoot
  const isTaskRunning = taskItems.some((taskItem) => taskItem.taskStatus === 1)

  useEffect(() => {
    if (!selectedItem?.vaultId) {
      return
    }
    void vaultStore.requestRefreshTaskList(selectedItem.vaultId, { isSilent: true })
    const timerId = window.setInterval(() => {
      void vaultStore.requestRefreshTaskList(selectedItem.vaultId, { isSilent: true })
    }, isTaskRunning ? 2500 : 6000)
    return () => {
      window.clearInterval(timerId)
    }
  }, [selectedItem?.vaultId, isTaskRunning])

  return (
    <div className="test-item-obsidian-access-points-root">
      <div className="ui-page-head">
        <div className="ui-page-title">obsidian access points</div>
        <div className="ui-page-desc">
          Load configured and database-backed Obsidian access points, verify the root folder, then browse files through file-access-smb.
        </div>
      </div>

      <div className="ui-control-btn-group test-item-obsidian-access-points-toolbar">
        <button
          type="button"
          className="ui-control-btn"
          disabled={isBusy}
          onClick={() => {
            void vaultStore.requestLoadObsidianAccessPoints('2a')
          }}
        >
          Refresh
        </button>
        <div className="test-item-obsidian-access-points-toolbar-text">
          {testState.isInitializing || testState.isLoadingAccessPoints ? 'loading access points' : testState.messageText || 'ready'}
        </div>
      </div>

      <div className="test-item-obsidian-access-points-layout">
        <div className="test-item-obsidian-access-points-list">
          <div className="ui-area-title">1. access points</div>
          {accessPoints.length === 0 ? (
            <div className="test-item-obsidian-access-points-empty">no access points configured</div>
          ) : accessPoints.map((item) => {
            const isSelected = item.vaultId === vaultStore.vaultIdSelected
            const itemRootState = vaultStore.getRootCheckState(item.vaultId)
            return (
              <div
                key={item.vaultId}
                role="button"
                tabIndex={0}
                className={`test-item-obsidian-access-points-card ${isSelected ? 'is-selected' : ''}`}
                onClick={() => {
                  vaultStore.setVaultIdSelected(item.vaultId)
                }}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault()
                    vaultStore.setVaultIdSelected(item.vaultId)
                  }
                }}
              >
                <div className="test-item-obsidian-access-points-card-title">{item.name}</div>
                <div className="test-item-obsidian-access-points-card-meta">id: {item.vaultId}</div>
                <div className="test-item-obsidian-access-points-card-meta">source: [{getObsidianAccessPointSourceLabel(item)}]</div>
                <div className="test-item-obsidian-access-points-card-meta">endpoint: {item.fileAccessSmbEndpointId || '-'}</div>
                <div className="test-item-obsidian-access-points-card-meta">file access point: {item.fileAccessPointName || item.fileAccessPointId || '-'}</div>
                <div className="test-item-obsidian-access-points-card-meta">root: {item.pathRoot}</div>
                {itemRootState.status !== 'idle' ? (
                  <div className={`test-item-obsidian-access-points-status status-${itemRootState.status}`}>
                    {itemRootState.messageText}
                  </div>
                ) : null}
              </div>
            )
          })}
        </div>

        <div className="test-item-obsidian-access-points-main">
          <div className="ui-area-title">2. root folder</div>
          {!selectedItem ? (
            <div className="test-item-obsidian-access-points-empty">select an access point</div>
          ) : (
            <>
              <div className="test-item-obsidian-access-points-detail">
                <div className="test-item-obsidian-access-points-detail-title">{selectedItem.name}</div>
                <div className="test-item-obsidian-access-points-detail-row">root folder: {selectedItem.pathRoot}</div>
                <div className="test-item-obsidian-access-points-detail-row">file access point id: {selectedItem.fileAccessPointId || '-'}</div>
              </div>
              <div className="ui-control-btn-group test-item-obsidian-access-points-actions">
                <button
                  type="button"
                  className="ui-control-btn"
                  disabled={isBusy}
                  onClick={() => {
                    void vaultStore.requestCheckRoot(selectedItem.vaultId)
                  }}
                >
                  Check Root Folder
                </button>
                {rootCheckState && rootCheckState.status !== 'idle' ? (
                  <div className={`test-item-obsidian-access-points-root-result status-${rootCheckState.status}`}>
                    {rootCheckState.messageText}
                  </div>
                ) : null}
              </div>
              {rootCheckState?.status === 'success' ? (
                <div className="test-item-obsidian-access-points-explorer">
                  <SmbFolderExplorer
                    store={vaultStore}
                    data={{
                      accessPointId: selectedItem.vaultId,
                      titleText: 'root files',
                    }}
                    config={{
                      bodyHeight: 340,
                      pathRoot: selectedItem.pathRoot,
                    }}
                  />
                </div>
              ) : null}
            </>
          )}
        </div>
      </div>

      <hr className="ui-divider" />

      <div className="test-item-obsidian-access-points-task-section">
        {!selectedItem ? (
          <div className="test-item-obsidian-access-points-empty">select an access point to view tasks</div>
        ) : (
          <TaskProgressPanel
            data={{
              titleText: '3. task items',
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
              if (eventType === 'refreshRequest' && selectedItem) {
                void vaultStore.requestRefreshTaskList(selectedItem.vaultId, { isSilent: false })
              }
              if (eventType === 'taskSelect' && selectedItem) {
                vaultStore.setTaskIdSelected(selectedItem.vaultId, `${eventData?.taskId ?? ''}`)
              }
              if (eventType === 'taskSelectionChange' && selectedItem) {
                vaultStore.setTaskIdsSelected(selectedItem.vaultId, eventData?.taskIds as string[] || [])
              }
              if (eventType === 'searchTextChange' && selectedItem) {
                vaultStore.setTaskSearchText(selectedItem.vaultId, `${eventData?.searchText ?? ''}`)
              }
              if (eventType === 'deleteRequest' && selectedItem) {
                const taskIds = Array.isArray(eventData?.taskIds) ? eventData.taskIds as string[] : [`${eventData?.taskId ?? ''}`]
                void vaultStore.requestDeleteTasks(selectedItem.vaultId, taskIds)
              }
              if (eventType === 'dismissMessageRequest' && selectedItem) {
                vaultStore.dismissIndexTaskMessage(selectedItem.vaultId)
              }
            }}
          />
        )}
      </div>
    </div>
  )
})

export default TestObsidianAccessPoints
