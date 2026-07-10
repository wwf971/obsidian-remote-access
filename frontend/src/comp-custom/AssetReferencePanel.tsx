import { useEffect, useRef } from 'react'
import { ItemList, MessageBar, PanelDual, RefreshIcon } from '@wwf971/react-comp-misc'
import type { AssetReferenceNoteItem, SearchResultItem } from '../store/vaultStore'
import { buildMessageBarItems } from './messageBarItems'
import './AssetReferencePanel.css'

type AssetReferencePanelData = {
  titleText: string
  assetQueryText: string
  assetItems: SearchResultItem[]
  assetObjIdSelected: string
  referenceItems: AssetReferenceNoteItem[]
  isAssetReferencedOnly: boolean
  assetControlScrollLeft: number
  isAssetMore: boolean
  assetCountLoaded: number
  assetMessageStatus: 'idle' | 'loading' | 'success' | 'error'
  assetMessageText: string
  referenceMessageStatus: 'idle' | 'loading' | 'success' | 'error'
  referenceMessageText: string
}

type AssetReferencePanelConfig = {
  isAssetSearching: boolean
  isReferenceLoading: boolean
}

type AssetReferencePanelProps = {
  data: AssetReferencePanelData
  config?: AssetReferencePanelConfig
  onEvent?: (eventType: string, eventData?: Record<string, unknown>) => void
}

const AssetReferencePanel = ({ data, config, onEvent }: AssetReferencePanelProps) => {
  const editRef = useRef<HTMLDivElement | null>(null)
  const controlRef = useRef<HTMLDivElement | null>(null)
  const isFocusedRef = useRef(false)
  const isAssetSearching = config?.isAssetSearching === true
  const isReferenceLoading = config?.isReferenceLoading === true
  const assetItemSelected = data.assetItems.find((assetItem) => assetItem.objId === data.assetObjIdSelected) || null

  useEffect(() => {
    const element = editRef.current
    if (!element || isFocusedRef.current) {
      return
    }
    if (element.textContent !== data.assetQueryText) {
      element.textContent = data.assetQueryText
    }
  }, [data.assetQueryText])

  useEffect(() => {
    const element = controlRef.current
    if (!element) {
      return
    }
    element.scrollLeft = data.assetControlScrollLeft
  }, [data.assetControlScrollLeft])

  return (
    <div className="asset-reference-panel-root">
      <div className="asset-reference-panel-title">{data.titleText}</div>
      <div className="asset-reference-panel-body">
        <PanelDual orientation="vertical" initialWidth={360}>
          <div className="asset-reference-panel-asset-side">
            <div className="asset-reference-panel-bar">
              <div
                ref={editRef}
                className="asset-reference-panel-query"
                contentEditable={!isAssetSearching}
                suppressContentEditableWarning={true}
                data-placeholder="search asset name or path"
                onFocus={() => {
                  isFocusedRef.current = true
                }}
                onBlur={(event) => {
                  isFocusedRef.current = false
                  onEvent?.('assetQueryChange', { assetQueryText: event.currentTarget.textContent || '' })
                }}
                onInput={(event) => {
                  onEvent?.('assetQueryChange', { assetQueryText: event.currentTarget.textContent || '' })
                }}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    event.preventDefault()
                    onEvent?.('assetSearchRequest')
                  }
                }}
              />
              <button
                type="button"
                className="ui-control-btn"
                disabled={isAssetSearching}
                onClick={() => onEvent?.('assetSearchRequest')}
              >
                Search
              </button>
            </div>
            <div
              className="asset-reference-panel-control-shell"
              onWheel={(event) => {
                const element = controlRef.current
                if (!element) {
                  return
                }
                event.preventDefault()
                onEvent?.('assetControlScroll', {
                  scrollLeft: element.scrollLeft + event.deltaY + event.deltaX,
                })
              }}
            >
              <div className="asset-reference-panel-control-scroll" ref={controlRef}>
                <button
                  type="button"
                  className={`asset-reference-panel-check-btn ${data.isAssetReferencedOnly ? 'is-checked' : ''}`}
                  onClick={() => onEvent?.('assetReferencedOnlyChange', { isAssetReferencedOnly: !data.isAssetReferencedOnly })}
                >
                  <span className="asset-reference-panel-check-box" />
                  <span>referenced only</span>
                </button>
                <button
                  type="button"
                  className="ui-control-btn asset-reference-panel-icon-btn"
                  disabled={isAssetSearching}
                  onClick={() => onEvent?.('assetSearchRequest')}
                  title="refresh asset search"
                >
                  <RefreshIcon />
                </button>
              </div>
            </div>
            <MessageBar
              data={{
                messageState: {
                  status: data.assetMessageStatus,
                  messageText: data.assetMessageText,
                },
                idleText: 'search indexed assets only',
                contentItems: buildMessageBarItems(data.assetMessageText, 'search indexed assets only'),
              }}
              config={{
                isBusy: isAssetSearching,
                isOneLine: true,
                isPersistent: true,
                heightSize: 'sm',
              }}
              onEvent={(eventType, eventData) => onEvent?.(eventType, eventData)}
            />
            {data.isAssetMore ? (
              <div className="asset-reference-panel-page-row">
                <div className="asset-reference-panel-page-text">
                  {data.assetCountLoaded} loaded, more available
                </div>
                <button
                  type="button"
                  className="ui-control-btn"
                  disabled={isAssetSearching}
                  onClick={() => onEvent?.('assetNextPageRequest')}
                >
                  Load More
                </button>
              </div>
            ) : null}
            <div className="asset-reference-panel-asset-list">
              <ItemList
                className="asset-reference-panel-item-list"
                data={{
                  items: data.assetItems,
                  selectedItemKey: data.assetObjIdSelected,
                }}
                config={{
                  isSearchEnabled: false,
                  isHeaderVisible: false,
                }}
                getItemKey={(assetItem) => `${assetItem.objId ?? ''}`}
                getItemLabel={(assetItem) => getAssetLabel(assetItem as SearchResultItem)}
                getItemDescription={(assetItem) => getAssetDescription(assetItem as SearchResultItem)}
                onEvent={(eventType, eventData) => {
                  if (eventType === 'itemSelect') {
                    onEvent?.('assetSelect', { assetObjId: `${eventData?.itemKey ?? ''}`, assetItem: eventData?.itemData })
                  }
                }}
              />
            </div>
          </div>
          <div className="asset-reference-panel-reference-side">
            <div className="asset-reference-panel-reference-head">
              <div className="asset-reference-panel-reference-title">
                {assetItemSelected ? assetItemSelected.name : 'no asset selected'}
              </div>
              <button
                type="button"
                className="ui-control-btn"
                disabled={!assetItemSelected || isReferenceLoading}
                onClick={() => {
                  if (assetItemSelected) {
                    onEvent?.('referenceRefreshRequest', { assetObjId: assetItemSelected.objId })
                  }
                }}
              >
                Refresh References
              </button>
            </div>
            {assetItemSelected ? (
              <div className="asset-reference-panel-asset-path">{assetItemSelected.path}</div>
            ) : null}
            <MessageBar
              data={{
                messageState: {
                  status: data.referenceMessageStatus,
                  messageText: data.referenceMessageText,
                },
                idleText: 'select an asset to load notes',
                contentItems: buildMessageBarItems(data.referenceMessageText, 'select an asset to load notes'),
              }}
              config={{
                isBusy: isReferenceLoading,
                isOneLine: true,
                isPersistent: true,
                heightSize: 'sm',
              }}
              onEvent={(eventType, eventData) => onEvent?.(eventType, eventData)}
            />
            <div className="asset-reference-panel-note-list">
              {data.referenceItems.length === 0 ? (
                <div className="asset-reference-panel-empty">no note reference</div>
              ) : data.referenceItems.map((noteItem) => (
                <div key={noteItem.objId} className="asset-reference-panel-note">
                  <div className="asset-reference-panel-note-title">{noteItem.name}</div>
                  <div className="asset-reference-panel-note-path">{noteItem.path}</div>
                  <div className="asset-reference-panel-line-list">
                    {noteItem.lineItems.map((lineItem, index) => (
                      <div key={`${noteItem.objId}-${lineItem.lineNo ?? index}-${index}`} className="asset-reference-panel-line">
                        <span className="asset-reference-panel-line-no">{lineItem.lineNo || '-'}</span>
                        <span className="asset-reference-panel-line-text">
                          {renderReferenceLine(lineItem.lineText || lineItem.linkText, assetItemSelected, lineItem.linkText)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </PanelDual>
      </div>
    </div>
  )
}

function getAssetLabel(assetItem: SearchResultItem) {
  return `${assetItem.name || assetItem.path || assetItem.objId}`
}

function getAssetDescription(assetItem: SearchResultItem) {
  const suffixText = assetItem.suffix ? ` ${assetItem.suffix}` : ''
  const sizeText = assetItem.sizeBytes ? ` ${assetItem.sizeBytes} bytes` : ''
  const referenceText = ` refs ${assetItem.referenceCount ?? 0}`
  return `${assetItem.path || ''}${suffixText}${sizeText}${referenceText}`
}

function renderReferenceLine(lineText: string, assetItem: SearchResultItem | null, linkText: string) {
  const pathParts = `${assetItem?.path || ''}`.split('/').filter(Boolean)
  const terms = [
    linkText,
    assetItem?.name || '',
    pathParts[pathParts.length - 1] || '',
  ].map((term) => `${term || ''}`.trim()).filter(Boolean)
  return renderTextHighlightAny(lineText, terms)
}

function renderTextHighlightAny(text: string, terms: string[]) {
  const source = `${text || ''}`
  const termItems = Array.from(new Set(terms)).sort((termA, termB) => termB.length - termA.length)
  if (source.length === 0 || termItems.length === 0) {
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
    <span key={index} className={part.isMatch ? 'asset-reference-panel-highlight' : ''}>
      {part.text}
    </span>
  ))
}

export default AssetReferencePanel
