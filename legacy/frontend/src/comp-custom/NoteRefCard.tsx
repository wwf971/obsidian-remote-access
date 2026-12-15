import type { ReactNode } from 'react'
import type { ReferenceLineItem } from '../store/vaultStore'
import './NoteRefCard.css'

export type NoteRefMentionItem = {
  mentionId: string
  mentionText: string
  labelText?: string
  data?: unknown
}

export type NoteRefLineItem = ReferenceLineItem & {
  mentionItems?: NoteRefMentionItem[]
}

type NoteRefCardData = {
  titleText: string
  pathText: string
  lineItems: NoteRefLineItem[]
  emptyText: string
  highlightTerms?: string[]
}

type NoteRefCardConfig = {
  actionText?: string
  isActionEnabled?: boolean
  isCardActionEnabled?: boolean
  isMentionClickable?: boolean
}

type NoteRefCardProps = {
  data: NoteRefCardData
  config?: NoteRefCardConfig
  onEvent?: (eventType: string, eventData?: Record<string, unknown>) => void
}

const NoteRefCard = ({ data, config, onEvent }: NoteRefCardProps) => {
  const isActionEnabled = config?.isActionEnabled === true
  const isCardActionEnabled = config?.isCardActionEnabled === true
  const isMentionClickable = config?.isMentionClickable !== false

  return (
    <div
      className={`note-ref-card-root ${isCardActionEnabled ? 'is-card-action-enabled' : ''}`}
      onClick={() => {
        if (isCardActionEnabled) {
          onEvent?.('actionClick')
        }
      }}
    >
      <div className="note-ref-card-head">
        <div className="note-ref-card-title">{data.titleText}</div>
        {isActionEnabled && config?.actionText ? (
          <button
            type="button"
            className="ui-control-btn note-ref-card-action-btn"
            onClick={(event) => {
              event.stopPropagation()
              onEvent?.('actionClick')
            }}
          >
            {config.actionText}
          </button>
        ) : null}
      </div>
      <div className="note-ref-card-path">{data.pathText || '-'}</div>
      <div className="note-ref-card-line-list">
        {data.lineItems.length === 0 ? (
          <div className="note-ref-card-empty">{data.emptyText}</div>
        ) : data.lineItems.map((lineItem, index) => (
          <div key={`${lineItem.lineNo ?? index}-${index}`} className="note-ref-card-line">
            <span className="note-ref-card-line-no">{lineItem.lineNo || '-'}</span>
            <span className="note-ref-card-line-text">
              {renderLineText({
                lineItem,
                highlightTerms: data.highlightTerms || [],
                isMentionClickable,
                onEvent,
              })}
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}

function renderLineText({
  lineItem,
  highlightTerms,
  isMentionClickable,
  onEvent,
}: {
  lineItem: NoteRefLineItem
  highlightTerms: string[]
  isMentionClickable: boolean
  onEvent?: (eventType: string, eventData?: Record<string, unknown>) => void
}) {
  const source = `${lineItem.lineText || lineItem.linkText || ''}`
  const mentionItems = normalizeMentionItems(lineItem)
  if (source.length === 0) {
    return ''
  }
  if (mentionItems.length > 0) {
    return renderMentionParts(source, mentionItems, lineItem, isMentionClickable, onEvent)
  }
  return renderHighlightParts(source, highlightTerms)
}

function normalizeMentionItems(lineItem: NoteRefLineItem) {
  const items = Array.isArray(lineItem.mentionItems) ? lineItem.mentionItems : []
  const normalizedItems = items
    .map((item, index) => ({
      mentionId: `${item.mentionId || index}`,
      mentionText: `${item.mentionText || ''}`,
      labelText: `${item.labelText || item.mentionText || ''}`,
      data: item.data,
    }))
    .filter((item) => item.mentionText.trim())
  if (normalizedItems.length > 0) {
    return normalizedItems
  }
  const linkText = `${lineItem.linkText || ''}`.trim()
  return linkText ? [{ mentionId: linkText, mentionText: linkText, labelText: linkText }] : []
}

function renderMentionParts(
  source: string,
  mentionItems: NoteRefMentionItem[],
  lineItem: NoteRefLineItem,
  isMentionClickable: boolean,
  onEvent?: (eventType: string, eventData?: Record<string, unknown>) => void,
) {
  const sourceLower = source.toLowerCase()
  const itemsSorted = mentionItems
    .filter((item) => item.mentionText.trim())
    .sort((itemA, itemB) => itemB.mentionText.length - itemA.mentionText.length)
  const parts: ReactNode[] = []
  let cursor = 0
  while (cursor < source.length) {
    let indexMatch = -1
    let itemMatch: NoteRefMentionItem | null = null
    for (const item of itemsSorted) {
      const index = sourceLower.indexOf(item.mentionText.toLowerCase(), cursor)
      if (index >= 0 && (indexMatch < 0 || index < indexMatch)) {
        indexMatch = index
        itemMatch = item
      }
    }
    if (indexMatch < 0 || !itemMatch) {
      parts.push(source.slice(cursor))
      break
    }
    if (indexMatch > cursor) {
      parts.push(source.slice(cursor, indexMatch))
    }
    const textMatch = source.slice(indexMatch, indexMatch + itemMatch.mentionText.length)
    parts.push(renderMentionPart(textMatch, itemMatch, lineItem, isMentionClickable, onEvent, parts.length))
    cursor = indexMatch + itemMatch.mentionText.length
  }
  return parts.map((part, index) => (
    <span key={index}>{part}</span>
  ))
}

function renderMentionPart(
  textMatch: string,
  mentionItem: NoteRefMentionItem,
  lineItem: NoteRefLineItem,
  isMentionClickable: boolean,
  onEvent?: (eventType: string, eventData?: Record<string, unknown>) => void,
  keyIndex = 0,
) {
  if (!isMentionClickable) {
    return <span className="note-ref-card-highlight">{textMatch}</span>
  }
  return (
    <button
      key={keyIndex}
      type="button"
      className="note-ref-card-mention-btn"
      title={mentionItem.labelText || mentionItem.mentionText}
      onClick={(event) => {
        event.stopPropagation()
        onEvent?.('mentionClick', { mentionItem, lineItem })
      }}
    >
      {textMatch}
    </button>
  )
}

function renderHighlightParts(source: string, terms: string[]) {
  const termItems = Array.from(new Set(terms.map((term) => `${term || ''}`.trim()).filter(Boolean)))
    .sort((termA, termB) => termB.length - termA.length)
  if (termItems.length === 0) {
    return source
  }
  const sourceLower = source.toLowerCase()
  const parts: Array<{ text: string, isMatch: boolean }> = []
  let cursor = 0
  while (cursor < source.length) {
    let indexMatch = -1
    let termMatch = ''
    for (const term of termItems) {
      const index = sourceLower.indexOf(term.toLowerCase(), cursor)
      if (index >= 0 && (indexMatch < 0 || index < indexMatch)) {
        indexMatch = index
        termMatch = term
      }
    }
    if (indexMatch < 0) {
      parts.push({ text: source.slice(cursor), isMatch: false })
      break
    }
    if (indexMatch > cursor) {
      parts.push({ text: source.slice(cursor, indexMatch), isMatch: false })
    }
    parts.push({ text: source.slice(indexMatch, indexMatch + termMatch.length), isMatch: true })
    cursor = indexMatch + termMatch.length
  }
  return parts.map((part, index) => (
    <span key={index} className={part.isMatch ? 'note-ref-card-highlight' : ''}>
      {part.text}
    </span>
  ))
}

export default NoteRefCard
