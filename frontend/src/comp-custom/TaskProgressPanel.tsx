import { FolderView, MessageBar, PanelDual, formatTimestamp10Ms } from '@wwf971/react-comp-misc'
import type { TaskItem } from '../store/vaultStore'
import { buildMessageBarItems } from './messageBarItems'
import './TaskProgressPanel.css'

type TaskProgressPanelData = {
  titleText: string
  messageStatus: 'idle' | 'loading' | 'success' | 'error'
  messageText: string
  taskItems: TaskItem[]
  taskIdSelected: string
  taskIdsSelected: string[]
  taskSearchText: string
}

type TaskProgressPanelConfig = {
  isLoading: boolean
}

type TaskProgressPanelProps = {
  data: TaskProgressPanelData
  config?: TaskProgressPanelConfig
  onEvent?: (eventType: string, eventData?: Record<string, unknown>) => void
}

const TaskProgressPanel = ({ data, config, onEvent }: TaskProgressPanelProps) => {
  const isLoading = config?.isLoading === true
  const taskItemSelected = data.taskItems.find((taskItem) => taskItem.taskId === data.taskIdSelected) || null
  const taskIdsSelected = data.taskIdsSelected.length > 0 ? data.taskIdsSelected : (data.taskIdSelected ? [data.taskIdSelected] : [])
  const taskItemsSelected = taskIdsSelected.map((taskId) => data.taskItems.find((taskItem) => taskItem.taskId === taskId)).filter(Boolean) as TaskItem[]
  const isDeleteDisabled = isLoading || taskItemsSelected.length === 0 || taskItemsSelected.some((taskItem) => taskItem.taskStatus === 1)
  const taskRows = data.taskItems.map((taskItem) => ({
    id: taskItem.taskId,
    data: {
      task: {
        titleText: getTaskLabel(taskItem),
        metaText: getTaskMetaText(taskItem),
      },
    },
  }))
  return (
    <div className="task-progress-panel-root">
      <div className="task-progress-panel-head">
        <div className="task-progress-panel-title">{data.titleText}</div>
        <div className="ui-control-btn-group">
          <button
            type="button"
            className="ui-control-btn"
            disabled={isLoading}
            onClick={() => onEvent?.('refreshRequest')}
          >
            Refresh
          </button>
          <button
            type="button"
            className="ui-control-btn is-danger"
            disabled={isDeleteDisabled}
            onClick={() => {
              if (taskItemsSelected.length > 0) {
                onEvent?.('deleteRequest', { taskIds: taskItemsSelected.map((taskItem) => taskItem.taskId) })
              }
            }}
          >
            Delete
          </button>
        </div>
      </div>
      <MessageBar
        data={{
          messageState: {
            status: data.messageStatus,
            messageText: data.messageText,
          },
          idleText: 'no task loaded',
          contentItems: buildMessageBarItems(data.messageText, 'no task loaded'),
        }}
        config={{
          isBusy: isLoading,
          isOneLine: true,
          isPersistent: true,
        }}
        onEvent={(eventType, eventData) => onEvent?.(eventType, eventData)}
      />
      <div className="task-progress-panel-body">
        <PanelDual orientation="vertical" initialWidth={320}>
          <div className="task-progress-panel-selector">
            <div className="task-progress-panel-list">
              <FolderView
                data={{
                  columns: {
                    task: { data: 'task' },
                  },
                  colsOrder: ['task'],
                  rows: taskRows,
                  rowIdsSelected: taskIdsSelected,
                  contextMenuItems: [
                    {
                      id: 'delete',
                      label: 'Delete',
                      isDisabled: isDeleteDisabled,
                    },
                  ],
                }}
                config={{
                  isListOnly: true,
                  isStatusBarVisible: false,
                  isLastColFilled: true,
                  selectionMode: 'multiple',
                  bodyHeight: 300,
                  compBodyByColId: () => TaskFolderRowCell,
                }}
                onEvent={(eventType, eventData) => {
                  if (eventType === 'rowIdsSelectedChange') {
                    const taskIds = Array.isArray(eventData?.rowIdsSelected) ? eventData.rowIdsSelected.map((taskId) => `${taskId}`) : []
                    onEvent?.('taskSelectionChange', { taskIds })
                  }
                  if (eventType === 'rowClick') {
                    onEvent?.('taskSelect', { taskId: `${eventData?.rowId ?? ''}` })
                  }
                  if (eventType === 'rowDelete') {
                    const taskIds = taskIdsSelected.length > 0 ? taskIdsSelected : [`${eventData?.rowId ?? ''}`]
                    onEvent?.('deleteRequest', { taskIds })
                  }
                  return { code: 0 }
                }}
              />
            </div>
            {data.taskItems.length === 0 ? (
              <div className="task-progress-panel-empty">no task</div>
            ) : null}
          </div>
          <div className="task-progress-panel-detail-wrap">
            {taskItemSelected ? (
              <div className={`task-progress-panel-detail status-${taskItemSelected.taskStatus}`}>
                <div className="task-progress-panel-row-title">
                  {getTaskLabel(taskItemSelected)}
                </div>
                <div className="task-progress-panel-row-meta">
                  id: {taskItemSelected.taskId} path: {getTaskPathText(taskItemSelected)}
                </div>
                <div className="task-progress-panel-time-grid">
                  {buildTaskTimes(taskItemSelected).map((timeItem) => (
                    <div key={timeItem.id} className="task-progress-panel-time">
                      <span className="task-progress-panel-time-label">{timeItem.label}</span>
                      <span className="task-progress-panel-time-value">{timeItem.value}</span>
                    </div>
                  ))}
                </div>
                <div className="task-progress-panel-stat-grid">
                  {buildTaskStats(taskItemSelected).map((statItem) => (
                    <div key={statItem.id} className="task-progress-panel-stat">
                      <span className="task-progress-panel-stat-label">{statItem.label}</span>
                      <span className="task-progress-panel-stat-value">{statItem.value}</span>
                    </div>
                  ))}
                </div>
                {taskItemSelected.taskInfo?.errorText ? (
                  <div className="task-progress-panel-error">{`${taskItemSelected.taskInfo.errorText}`}</div>
                ) : null}
              </div>
            ) : (
              <div className="task-progress-panel-empty">select one task</div>
            )}
          </div>
        </PanelDual>
      </div>
    </div>
  )
}

const TaskFolderRowCell = ({ data }: { data?: { titleText?: string, metaText?: string } }) => (
  <div className="task-progress-panel-folder-row">
    <div className="task-progress-panel-folder-title">{data?.titleText || ''}</div>
    <div className="task-progress-panel-folder-meta">{data?.metaText || ''}</div>
  </div>
)

function getTaskLabel(taskItem: TaskItem) {
  const pathText = getTaskPathText(taskItem)
  return `${taskItem.taskType || 'task'} [${taskItem.taskStatusText || taskItem.taskStatus}] ${pathText}`
}

function getTaskMetaText(taskItem: TaskItem) {
  const info = taskItem.taskInfo || {}
  return `indexed ${getCountIndexMetadataAndContent(info)}, indexed metadata only ${getCountIndexMetadataOnly(info)}`
}

function getTaskPathText(taskItem: TaskItem) {
  return `${taskItem.taskInfo?.path ?? taskItem.taskInfo?.smbPath ?? '-'}`
}

function buildTaskStats(taskItem: TaskItem) {
  const info = taskItem.taskInfo || {}
  return [
    { id: 'seen', label: 'seen', value: info.countSeen ?? '-' },
    { id: 'upserted', label: 'upserted', value: info.countUpserted ?? '-' },
    {
      id: 'index-metadata-and-content',
      label: 'indexed',
      value: getCountIndexMetadataAndContent(info),
    },
    {
      id: 'index-metadata-only',
      label: `indexed metadata only${formatReasonBracket(info.reasonIndexMetadataOnlyCounts, [
        ['folder', 'folder'],
        ['binary', 'binary'],
        ['pathOnly', 'path only'],
        ['contentExcluded', 'content excluded'],
        ['tooManyLines', 'too many lines'],
      ])}`,
      value: getCountIndexMetadataOnly(info),
    },
    {
      id: 'skip-fully',
      label: `skip fully${formatReasonBracket(info.reasonSkipFullyCounts, [
        ['excluded', 'excluded'],
        ['unchanged', 'unchanged'],
      ])}`,
      value: info.countSkipFully ?? '-',
    },
    { id: 'deleted', label: 'deleted', value: info.countDeleted ?? '-' },
  ]
}

function getCountIndexMetadataAndContent(info: Record<string, any>) {
  return info.countIndexMetadataAndContent ?? '-'
}

function getCountIndexMetadataOnly(info: Record<string, any>) {
  return info.countIndexMetadataOnly ?? '-'
}

function formatReasonBracket(reasonCounts: Record<string, any> | undefined, entries: Array<[string, string]>) {
  if (!reasonCounts) {
    return ''
  }
  const parts = entries
    .map(([key, label]) => {
      const value = Number(reasonCounts[key] ?? 0)
      return value > 0 ? `${label} ${value}` : ''
    })
    .filter(Boolean)
  return parts.length > 0 ? ` [${parts.join(', ')}]` : ''
}

function buildTaskTimes(taskItem: TaskItem) {
  return [
    { id: 'start', label: 'start', value: formatTaskTime(taskItem.startedAt, taskItem.startedAtTimezone) },
    { id: 'end', label: 'end', value: formatTaskTime(getTaskEndTime(taskItem), getTaskEndTimezone(taskItem)) },
    { id: 'time-cost', label: 'time consumption', value: formatTaskDuration(taskItem) },
  ]
}

function getTaskEndTime(taskItem: TaskItem) {
  if (taskItem.finishedAt) {
    return taskItem.finishedAt
  }
  if (taskItem.taskStatus !== 1 && taskItem.updateAt) {
    return taskItem.updateAt
  }
  return ''
}

function getTaskEndTimezone(taskItem: TaskItem) {
  if (taskItem.finishedAt) {
    return taskItem.finishedAtTimezone
  }
  if (taskItem.taskStatus !== 1 && taskItem.updateAt) {
    return taskItem.updateAtTimezone
  }
  return undefined
}

function formatTaskTime(timeText?: string, timezoneMinute?: number) {
  const timeMs = parseTaskTimeMs(timeText)
  if (timeMs === null) {
    return '-'
  }
  return formatTimestamp10Ms(timeMs, Number(timezoneMinute ?? 0) / 60)
}

function formatTaskDuration(taskItem: TaskItem) {
  const startMs = parseTaskTimeMs(taskItem.startedAt)
  if (startMs === null) {
    return '-'
  }
  const endMs = parseTaskTimeMs(getTaskEndTime(taskItem)) ?? Date.now()
  const durationMs = Math.max(0, endMs - startMs)
  const totalCentiseconds = Math.floor(durationMs / 10)
  const centiseconds = totalCentiseconds % 100
  const totalSeconds = Math.floor(totalCentiseconds / 100)
  const seconds = totalSeconds % 60
  const totalMinutes = Math.floor(totalSeconds / 60)
  const minutes = totalMinutes % 60
  const hours = Math.floor(totalMinutes / 60)
  return `${hours}:${padNumber(minutes, 2)}:${padNumber(seconds, 2)}.${padNumber(centiseconds, 2)}`
}

function parseTaskTimeMs(timeText?: string) {
  const value = `${timeText || ''}`.trim()
  if (!value) {
    return null
  }
  const timeMs = Date.parse(value)
  return Number.isFinite(timeMs) ? timeMs : null
}

function padNumber(value: number, length: number) {
  return `${Math.trunc(value)}`.padStart(length, '0')
}

export default TaskProgressPanel
