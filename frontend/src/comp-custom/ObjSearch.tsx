import { useEffect, useRef } from 'react'
import { MessageBar } from '@wwf971/react-comp-misc'
import type { SearchResultItem } from '../store/vaultStore'
import { buildMessageBarItems } from './messageBarItems'
import './ObjSearch.css'

export type ObjSearchModeItem = {
  modeId: string
  labelText: string
}

type ObjSearchData = {
  titleText: string
  queryText: string
  messageStatus: 'idle' | 'loading' | 'success' | 'error'
  messageText: string
  resultItems: SearchResultItem[]
  modeItems?: ObjSearchModeItem[]
  modeIdSelected?: string
  modeIdsSelected?: string[]
  isDropdownOpen?: boolean
}

type ObjSearchConfig = {
  isSearching: boolean
  displayMode?: 'panel' | 'dropdown'
  dropdownMaxHeightSize?: 'sm' | 'md' | 'lg'
  isSearchOnInput?: boolean
  searchDelayMs?: number
  isInputDisabledDuringSearch?: boolean
  isModeVisible?: boolean
  isMessageVisible?: boolean
  isLineHitsVisible?: boolean
  isPreviewEnabled?: boolean
  isSelectEnabled?: boolean
  disabledResultTypeIds?: string[]
  placeholderText?: string
  idleText?: string
  selectText?: string
}

type ObjSearchProps = {
  data: ObjSearchData
  config?: ObjSearchConfig
  onEvent?: (eventType: string, eventData?: Record<string, unknown>) => void
}

const ObjSearch = ({ data, config, onEvent }: ObjSearchProps) => {
  const rootRef = useRef<HTMLDivElement | null>(null)
  const editRef = useRef<HTMLDivElement | null>(null)
  const isFocusedRef = useRef(false)
  const searchTimerRef = useRef<number | null>(null)
  const searchRequestIdRef = useRef(0)
  const isSearching = config?.isSearching === true
  const displayMode = config?.displayMode === 'dropdown' ? 'dropdown' : 'panel'
  const dropdownMaxHeightSize: 'sm' | 'md' | 'lg' = config?.dropdownMaxHeightSize === 'sm'
    || config?.dropdownMaxHeightSize === 'md'
    || config?.dropdownMaxHeightSize === 'lg'
    ? config.dropdownMaxHeightSize
    : 'md'
  const isSearchOnInput = config?.isSearchOnInput === true
  const searchDelayMs = Math.max(0, Number(config?.searchDelayMs ?? 400))
  const isInputDisabledDuringSearch = config?.isInputDisabledDuringSearch !== false
  const isModeVisible = config?.isModeVisible === true && (data.modeItems?.length || 0) > 0
  const isMessageVisible = config?.isMessageVisible !== false
  const isLineHitsVisible = config?.isLineHitsVisible !== false
  const isPreviewEnabled = config?.isPreviewEnabled !== false
  const isSelectEnabled = config?.isSelectEnabled === true
  const disabledResultTypeIdSet = new Set(config?.disabledResultTypeIds || [])
  const placeholderText = config?.placeholderText || 'search indexed objects'
  const idleText = config?.idleText || 'ready'
  const selectText = config?.selectText || 'Select'
  const modeIdSelectedSet = new Set(data.modeIdsSelected || (data.modeIdSelected ? [data.modeIdSelected] : []))
  const isDropdownBodyVisible = displayMode !== 'dropdown' || data.isDropdownOpen === true

  const requestSearch = (queryText: string) => {
    searchRequestIdRef.current += 1
    onEvent?.('searchRequest', {
      queryText,
      searchRequestId: searchRequestIdRef.current,
    })
  }

  const scheduleInputSearch = (queryText: string) => {
    if (!isSearchOnInput) {
      return
    }
    if (searchTimerRef.current !== null) {
      window.clearTimeout(searchTimerRef.current)
    }
    searchTimerRef.current = window.setTimeout(() => {
      searchTimerRef.current = null
      requestSearch(queryText)
    }, searchDelayMs)
  }

  useEffect(() => {
    const element = editRef.current
    if (!element || isFocusedRef.current) {
      return
    }
    if (element.textContent !== data.queryText) {
      element.textContent = data.queryText
    }
  }, [data.queryText])

  useEffect(() => () => {
    if (searchTimerRef.current !== null) {
      window.clearTimeout(searchTimerRef.current)
    }
  }, [])

  useEffect(() => {
    if (displayMode !== 'dropdown' || data.isDropdownOpen !== true) {
      return
    }
    const handlePointerDown = (event: PointerEvent) => {
      const rootElement = rootRef.current
      if (!rootElement || rootElement.contains(event.target as Node)) {
        return
      }
      onEvent?.('dropdownOpenChange', { isDropdownOpen: false })
    }
    window.addEventListener('pointerdown', handlePointerDown)
    return () => {
      window.removeEventListener('pointerdown', handlePointerDown)
    }
  }, [data.isDropdownOpen, displayMode, onEvent])

  return (
    <div ref={rootRef} className={`obj-search-root obj-search-root-${displayMode} obj-search-dropdown-height-${dropdownMaxHeightSize}`}>
      {data.titleText ? <div className="obj-search-title">{data.titleText}</div> : null}
      <div className="obj-search-bar">
        <div
          ref={editRef}
          className="obj-search-query"
          contentEditable={!isInputDisabledDuringSearch || !isSearching}
          suppressContentEditableWarning={true}
          data-placeholder={placeholderText}
          onFocus={() => {
            isFocusedRef.current = true
            onEvent?.('dropdownOpenChange', { isDropdownOpen: true })
          }}
          onBlur={(event) => {
            isFocusedRef.current = false
            onEvent?.('queryChange', { queryText: event.currentTarget.textContent || '' })
          }}
          onInput={(event) => {
            const queryText = event.currentTarget.textContent || ''
            onEvent?.('queryChange', { queryText })
            onEvent?.('dropdownOpenChange', { isDropdownOpen: true })
            scheduleInputSearch(queryText)
          }}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              onEvent?.('dropdownOpenChange', { isDropdownOpen: true })
              requestSearch(event.currentTarget.textContent || '')
            }
          }}
        />
        <button
          type="button"
          className="ui-control-btn"
          disabled={isSearching}
          onClick={() => {
            onEvent?.('dropdownOpenChange', { isDropdownOpen: true })
            requestSearch(editRef.current?.textContent || data.queryText || '')
          }}
        >
          Search
        </button>
      </div>
      {isDropdownBodyVisible ? (
        <div className="obj-search-body">
          {isModeVisible ? (
            <div className="obj-search-mode-row">
              {data.modeItems?.map((modeItem) => (
                <button
                  key={modeItem.modeId}
                  type="button"
                  className={`obj-search-mode-btn ${modeIdSelectedSet.has(modeItem.modeId) ? 'is-selected' : ''}`}
                  disabled={isSearching}
                  onClick={() => {
                    onEvent?.('dropdownOpenChange', { isDropdownOpen: true })
                    onEvent?.('modeChange', { modeId: modeItem.modeId })
                  }}
                >
                  {modeItem.labelText}
                </button>
              ))}
            </div>
          ) : null}
          {isMessageVisible ? (
            <MessageBar
              data={{
                messageState: {
                  status: data.messageStatus,
                  messageText: data.messageText,
                },
                idleText,
                contentItems: buildMessageBarItems(data.messageText, idleText),
              }}
              config={{
                isBusy: isSearching,
                isOneLine: true,
                isPersistent: true,
                heightSize: displayMode === 'dropdown' ? 'sm' : undefined,
              }}
              onEvent={(eventType, eventData) => onEvent?.(eventType, eventData)}
            />
          ) : null}
          <div className="obj-search-results">
            {data.resultItems.length === 0 ? (
              <div className="obj-search-empty">no search result</div>
            ) : data.resultItems.map((resultItem) => {
              const isResultDisabled = getResultTypeIds(resultItem).some((typeId) => disabledResultTypeIdSet.has(typeId))
              return (
                <div
                  key={resultItem.objId}
                  className={`obj-search-result ${isSelectEnabled && !isResultDisabled ? 'is-select-enabled' : ''} ${isResultDisabled ? 'is-disabled' : ''}`}
                  aria-disabled={isResultDisabled ? 'true' : 'false'}
                  onClick={() => {
                    if (isSelectEnabled && !isResultDisabled) {
                      onEvent?.('itemSelect', { resultItem })
                      onEvent?.('dropdownOpenChange', { isDropdownOpen: false })
                    }
                  }}
                >
                  <div className="obj-search-result-head">
                    <div className="obj-search-title-action-line">
                      <div className="obj-search-result-title">
                        {renderHighlightText(getHighlightFirst(resultItem.highlight.name) || resultItem.name)}
                      </div>
                      {isSelectEnabled && !isResultDisabled ? (
                        <span className="obj-search-result-action">{selectText}</span>
                      ) : null}
                      {isPreviewEnabled && !isResultDisabled && isMarkdownPath(resultItem.path || resultItem.name) ? (
                        <button
                          type="button"
                          className="ui-control-btn"
                          onClick={(event) => {
                            event.stopPropagation()
                            onEvent?.('previewRequest', { resultItem })
                          }}
                        >
                          Preview
                        </button>
                      ) : null}
                    </div>
                    <div className="obj-search-result-score">score: {formatScore(resultItem.score)}</div>
                  </div>
                  <div className="obj-search-result-path">
                    {renderHighlightText(getHighlightFirst(resultItem.highlight.path) || resultItem.path)}
                  </div>
                  {isLineHitsVisible ? (
                    <div className="obj-search-line-list">
                      {resultItem.lineHits.length === 0 ? (
                        <div className="obj-search-line-empty">no content line match</div>
                      ) : resultItem.lineHits.map((lineHit, index) => (
                        <div key={`${resultItem.objId}-${lineHit.lineNo ?? index}`} className="obj-search-line">
                          <span className="obj-search-line-no">{lineHit.lineNo ?? '-'}</span>
                          <span className="obj-search-line-text">
                            {renderHighlightText(lineHit.highlightText || lineHit.text)}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              )
            })}
          </div>
        </div>
      ) : null}
    </div>
  )
}

function getResultTypeIds(resultItem: SearchResultItem) {
  const typeIds = []
  if (resultItem.isDir === true) {
    typeIds.push('dir', 'folder')
  } else {
    typeIds.push('file')
  }
  if (resultItem.isNote === true) {
    typeIds.push('note')
  } else if (resultItem.isDir !== true) {
    typeIds.push('nonNoteFile')
  }
  return typeIds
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
    <span key={index} className={part.isMatch ? 'obj-search-highlight' : ''}>
      {part.text}
    </span>
  ))
}

export default ObjSearch
