import { useEffect, useRef } from 'react'
import { MessageBar } from '@wwf971/react-comp-misc'
import type { SearchResultItem } from '../store/vaultStore'
import { buildMessageBarItems } from './messageBarItems'
import './ObjSearchPanel.css'

type ObjSearchPanelData = {
  titleText: string
  queryText: string
  messageStatus: 'idle' | 'loading' | 'success' | 'error'
  messageText: string
  resultItems: SearchResultItem[]
}

type ObjSearchPanelConfig = {
  isSearching: boolean
}

type ObjSearchPanelProps = {
  data: ObjSearchPanelData
  config?: ObjSearchPanelConfig
  onEvent?: (eventType: string, eventData?: Record<string, unknown>) => void
}

const ObjSearchPanel = ({ data, config, onEvent }: ObjSearchPanelProps) => {
  const editRef = useRef<HTMLDivElement | null>(null)
  const isFocusedRef = useRef(false)
  const isSearching = config?.isSearching === true

  useEffect(() => {
    const element = editRef.current
    if (!element || isFocusedRef.current) {
      return
    }
    if (element.textContent !== data.queryText) {
      element.textContent = data.queryText
    }
  }, [data.queryText])

  return (
    <div className="obj-search-panel-root">
      <div className="obj-search-panel-title">{data.titleText}</div>
      <div className="obj-search-panel-bar">
        <div
          ref={editRef}
          className="obj-search-panel-query"
          contentEditable={!isSearching}
          suppressContentEditableWarning={true}
          data-placeholder="search indexed notes"
          onFocus={() => {
            isFocusedRef.current = true
          }}
          onBlur={(event) => {
            isFocusedRef.current = false
            onEvent?.('queryChange', { queryText: event.currentTarget.textContent || '' })
          }}
          onInput={(event) => {
            onEvent?.('queryChange', { queryText: event.currentTarget.textContent || '' })
          }}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              onEvent?.('searchRequest')
            }
          }}
        />
        <button
          type="button"
          className="ui-control-btn"
          disabled={isSearching}
          onClick={() => onEvent?.('searchRequest')}
        >
          Search
        </button>
      </div>
      <MessageBar
        data={{
          messageState: {
            status: data.messageStatus,
            messageText: data.messageText,
          },
          idleText: 'ready',
          contentItems: buildMessageBarItems(data.messageText, 'ready'),
        }}
        config={{
          isBusy: isSearching,
          isOneLine: true,
          isPersistent: true,
        }}
        onEvent={(eventType, eventData) => onEvent?.(eventType, eventData)}
      />
      <div className="obj-search-panel-results">
        {data.resultItems.length === 0 ? (
          <div className="obj-search-panel-empty">no search result</div>
        ) : data.resultItems.map((resultItem) => (
          <div key={resultItem.objId} className="obj-search-panel-result">
            <div className="obj-search-panel-result-head">
              <div className="obj-search-panel-title-action-line">
                <div className="obj-search-panel-result-title">
                  {renderHighlightText(getHighlightFirst(resultItem.highlight.name) || resultItem.name)}
                </div>
                {isMarkdownPath(resultItem.path || resultItem.name) ? (
                  <button
                    type="button"
                    className="ui-control-btn"
                    onClick={() => onEvent?.('previewRequest', { resultItem })}
                  >
                    Preview
                  </button>
                ) : null}
              </div>
              <div className="obj-search-panel-result-score">score: {formatScore(resultItem.score)}</div>
            </div>
            <div className="obj-search-panel-result-path">
              {renderHighlightText(getHighlightFirst(resultItem.highlight.path) || resultItem.path)}
            </div>
            <div className="obj-search-panel-line-list">
              {resultItem.lineHits.length === 0 ? (
                <div className="obj-search-panel-line-empty">no content line match</div>
              ) : resultItem.lineHits.map((lineHit, index) => (
                <div key={`${resultItem.objId}-${lineHit.lineNo ?? index}`} className="obj-search-panel-line">
                  <span className="obj-search-panel-line-no">{lineHit.lineNo ?? '-'}</span>
                  <span className="obj-search-panel-line-text">
                    {renderHighlightText(lineHit.highlightText || lineHit.text)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function getHighlightFirst(value: unknown) {
  return Array.isArray(value) ? `${value[0] ?? ''}` : ''
}

function formatScore(score: unknown) {
  const scoreNumber = Number(score || 0)
  return Number.isFinite(scoreNumber) ? scoreNumber.toFixed(2) : '-'
}

function isMarkdownPath(path: string) {
  return /\.(md|markdown)$/i.test(`${path || ''}`)
}

function renderHighlightText(text: string) {
  const startTag = '[[HIGHLIGHT_START]]'
  const endTag = '[[HIGHLIGHT_END]]'
  const parts: Array<{ text: string, isMatch: boolean }> = []
  let cursor = 0
  const source = `${text || ''}`
  while (cursor < source.length) {
    const startIndex = source.indexOf(startTag, cursor)
    if (startIndex < 0) {
      parts.push({ text: source.slice(cursor), isMatch: false })
      break
    }
    if (startIndex > cursor) {
      parts.push({ text: source.slice(cursor, startIndex), isMatch: false })
    }
    const matchStart = startIndex + startTag.length
    const endIndex = source.indexOf(endTag, matchStart)
    if (endIndex < 0) {
      parts.push({ text: source.slice(startIndex), isMatch: false })
      break
    }
    parts.push({ text: source.slice(matchStart, endIndex), isMatch: true })
    cursor = endIndex + endTag.length
  }
  if (parts.length === 0) {
    return source
  }
  return parts.map((part, index) => (
    <span key={index} className={part.isMatch ? 'obj-search-panel-highlight' : ''}>
      {part.text}
    </span>
  ))
}

export default ObjSearchPanel
