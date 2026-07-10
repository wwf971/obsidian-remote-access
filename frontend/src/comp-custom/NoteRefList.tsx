import type { NoteRefItem } from '../store/vaultStore'
import NoteRefCard, { type NoteRefLineItem } from './NoteRefCard'
import './NoteRefList.css'

type NoteRefListData = {
  refItems: NoteRefItem[]
  emptyText: string
  highlightTerms?: string[]
  highlightTermsByObjId?: Record<string, string[]>
}

type NoteRefListConfig = {
  isJumpEnabled?: boolean
  jumpText?: string
}

type NoteRefListProps = {
  data: NoteRefListData
  config?: NoteRefListConfig
  onEvent?: (eventType: string, eventData?: Record<string, unknown>) => void
}

const NoteRefList = ({ data, config, onEvent }: NoteRefListProps) => {
  const isJumpEnabled = config?.isJumpEnabled === true
  const jumpText = config?.jumpText || 'Jump'

  return (
    <div className="note-ref-list-root">
      {data.refItems.length === 0 ? (
        <div className="note-ref-list-empty">{data.emptyText}</div>
      ) : data.refItems.map((noteItem) => (
        <NoteRefCard
          key={noteItem.objId}
          data={{
            titleText: noteItem.name || noteItem.path || noteItem.objId,
            pathText: noteItem.path || '-',
            lineItems: noteItem.lineItems as NoteRefLineItem[],
            emptyText: 'no line reference',
            highlightTerms: buildHighlightTerms(noteItem, data),
          }}
          config={{
            actionText: jumpText,
            isActionEnabled: isJumpEnabled,
            isCardActionEnabled: isJumpEnabled,
          }}
          onEvent={(eventType, eventData) => {
            if (eventType === 'actionClick') {
              onEvent?.('refJump', { refItem: noteItem })
              return
            }
            onEvent?.(eventType, { ...eventData, refItem: noteItem })
          }}
        />
      ))}
    </div>
  )
}

function buildHighlightTerms(noteItem: NoteRefItem, data: NoteRefListData) {
  const pathParts = `${noteItem.path || ''}`.split('/').filter(Boolean)
  return [
    ...(data.highlightTerms || []),
    ...(data.highlightTermsByObjId?.[noteItem.objId] || []),
    noteItem.name || '',
    pathParts[pathParts.length - 1] || '',
  ].map((term) => `${term || ''}`.trim()).filter(Boolean)
}

export default NoteRefList
