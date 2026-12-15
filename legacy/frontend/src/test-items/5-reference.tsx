import { observer } from 'mobx-react-lite'
import { MessageBar, PanelDual, PathBar, SpinningCircle } from '@wwf971/react-comp-misc'
import NoteRefCard, { type NoteRefLineItem } from '../comp-custom/NoteRefCard'
import NoteRefList from '../comp-custom/NoteRefList'
import ObjSearch, { type ObjSearchModeItem } from '../comp-custom/ObjSearch'
import { buildMessageBarItems } from '../comp-custom/messageBarItems'
import { getObsidianAccessPointSourceLabel, type NoteRefItem, type SearchResultItem, vaultStore } from '../store/vaultStore'
import './5-reference.css'

const TestRef = observer(() => {
  const testState = vaultStore.getTestState('5')
  const accessPoints = vaultStore.obsidianAccessPointItems
  const itemSelected = vaultStore.accessPointSelected
  const stateRef = itemSelected ? vaultStore.getNoteRefState(itemSelected.vaultId) : null
  const isBusy = testState.isInitializing
    || testState.isLoadingAccessPoints
    || stateRef?.isSearching === true
    || stateRef?.isJumpScanProcessing === true
    || stateRef?.isRefLoading === true
  const currentTerms = getRefHighlightTerms(stateRef?.currentItem || null)
  const currentForwardLineItems = stateRef ? buildCurrentForwardLineItems(stateRef.forwardItems) : []

  return (
    <div className="test-item-ref-root">
      <div className="ui-page-head">
        <div className="ui-page-title">5. reference</div>
        <div className="ui-page-desc">
          Load one indexed note by vault path, inspect forward links and backlinks, then jump between linked notes.
        </div>
      </div>

      <div className="ui-control-btn-group test-item-ref-toolbar">
        <button
          type="button"
          className="ui-control-btn"
          disabled={testState.isInitializing || testState.isLoadingAccessPoints}
          onClick={() => {
            void vaultStore.requestLoadObsidianAccessPoints('5')
          }}
        >
          Refresh Access Points
        </button>
        <div className="test-item-ref-toolbar-text">
          {testState.isInitializing || testState.isLoadingAccessPoints ? 'loading access points' : testState.messageText || 'ready'}
        </div>
      </div>

      <div className="test-item-ref-section">
        <div className="ui-area-title">1. access point</div>
        <div className="test-item-ref-access-list">
          {accessPoints.length === 0 ? (
            <div className="test-item-ref-empty">no access point configured</div>
          ) : accessPoints.map((item) => {
            const isSelected = item.vaultId === vaultStore.vaultIdSelected
            return (
              <button
                key={item.vaultId}
                type="button"
                className={`test-item-ref-access-btn ${isSelected ? 'is-selected' : ''}`}
                onClick={() => {
                  vaultStore.setVaultIdSelected(item.vaultId)
                }}
              >
                <span className="test-item-ref-access-name">{item.name}</span>
                <span className="test-item-ref-access-meta">
                  [{getObsidianAccessPointSourceLabel(item)}] root: {item.pathRoot}
                </span>
              </button>
            )
          })}
        </div>
      </div>

      <hr className="ui-divider" />

      <div className="test-item-ref-section">
        <div className="ui-area-title">2. reference jump</div>
        {!itemSelected || !stateRef ? (
          <div className="test-item-ref-empty">select an access point</div>
        ) : (
          <>
            <ObjSearch
              data={{
                titleText: 'note path selector',
                queryText: stateRef.searchQueryText,
                messageStatus: stateRef.searchMessageStatus,
                messageText: stateRef.searchMessageText,
                resultItems: stateRef.searchResultItems,
                modeItems: objSearchModeItems,
                modeIdsSelected: stateRef.searchModeIdsSelected,
                isDropdownOpen: stateRef.isSearchDropdownOpen,
              }}
              config={{
                isSearching: stateRef.isSearching,
                displayMode: 'dropdown',
                dropdownMaxHeightSize: 'sm',
                isSearchOnInput: true,
                searchDelayMs: 350,
                isInputDisabledDuringSearch: false,
                isModeVisible: true,
                isLineHitsVisible: false,
                isPreviewEnabled: false,
                isSelectEnabled: true,
                disabledResultTypeIds: ['dir'],
                placeholderText: 'search note name or path',
                idleText: 'search indexed objects',
                selectText: 'Use',
              }}
              onEvent={(eventType, eventData) => {
                if (eventType === 'queryChange') {
                  vaultStore.setNoteRefSearchQueryText(itemSelected.vaultId, `${eventData?.queryText ?? ''}`)
                }
                if (eventType === 'modeChange') {
                  vaultStore.setNoteRefSearchModeId(itemSelected.vaultId, `${eventData?.modeId ?? ''}`)
                }
                if (eventType === 'dropdownOpenChange') {
                  vaultStore.setNoteRefSearchDropdownOpen(itemSelected.vaultId, eventData?.isDropdownOpen === true)
                }
                if (eventType === 'searchRequest') {
                  void vaultStore.requestSearchNoteRefItems(itemSelected.vaultId, {
                    queryText: `${eventData?.queryText ?? stateRef.searchQueryText}`,
                  })
                }
                if (eventType === 'itemSelect') {
                  const resultItem = eventData?.resultItem as SearchResultItem | undefined
                  vaultStore.setNoteRefPathText(itemSelected.vaultId, `${resultItem?.path ?? ''}`)
                  vaultStore.setNoteRefSearchDropdownOpen(itemSelected.vaultId, false)
                  if (isSearchResultNoteLike(resultItem)) {
                    void vaultStore.requestLoadNoteRefs(itemSelected.vaultId, resultItem.path, { objId: resultItem.objId })
                  }
                }
                if (eventType === 'dismissMessageRequest') {
                  vaultStore.dismissNoteRefSearchMessage(itemSelected.vaultId)
                }
              }}
            />
            <div className="test-item-ref-path-row">
              <div className="test-item-ref-path-wrap">
                <PathBar
                  pathData={buildPathData(stateRef.pathText)}
                  addSlashBeforeFirstSeg={true}
                  appendTrailingSlash={false}
                  height={30}
                  onPathChangeCommit={(pathData: { segments?: Array<{ name?: string }> }) => (
                    vaultStore.requestLoadNoteRefs(itemSelected.vaultId, buildPathText(pathData))
                  )}
                />
              </div>
              <button
                type="button"
                className="ui-control-btn"
                disabled={isBusy}
                onClick={() => {
                  void vaultStore.requestLoadNoteRefs(itemSelected.vaultId)
                }}
              >
                Load
              </button>
            </div>
            <MessageBar
              data={{
                messageState: {
                  status: stateRef.messageStatus,
                  messageText: stateRef.messageText,
                },
                idleText: 'enter note path',
                contentItems: buildMessageBarItems(stateRef.messageText, 'enter note path'),
              }}
              config={{
                isBusy: stateRef.isRefLoading,
                isOneLine: true,
                isPersistent: true,
                heightSize: 'sm',
              }}
              onEvent={(eventType) => {
                if (eventType === 'dismissMessageRequest') {
                  vaultStore.dismissNoteRefMessage(itemSelected.vaultId)
                }
              }}
            />
            {stateRef.isJumpScanPromptOpen && stateRef.pendingJumpItem ? (
              <div className="test-item-ref-tooltip">
                <div className="test-item-ref-tooltip-title">Update linked note?</div>
                <div className="test-item-ref-tooltip-path">{stateRef.pendingJumpItem.path}</div>
                <div className="test-item-ref-tooltip-text">
                  This target is not confirmed as an indexed note. Update it now, then jump if it succeeds.
                </div>
                <div className="test-item-ref-tooltip-actions">
                  {stateRef.isJumpScanProcessing ? (
                    <div className="test-item-ref-tooltip-busy">
                      <SpinningCircle width={14} height={14} />
                      <span>updating</span>
                    </div>
                  ) : null}
                  <button
                    type="button"
                    className="ui-control-btn"
                    disabled={stateRef.isJumpScanProcessing}
                    onClick={() => {
                      void vaultStore.requestUpdateAndJumpNoteRef(itemSelected.vaultId)
                    }}
                  >
                    Update And Jump
                  </button>
                  <button
                    type="button"
                    className="ui-control-btn"
                    disabled={stateRef.isJumpScanProcessing}
                    onClick={() => {
                      vaultStore.closeNoteRefJumpScanPrompt(itemSelected.vaultId)
                    }}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            ) : null}
            <div className="test-item-ref-panel-shell">
              <PanelDual orientation="vertical" initialRatio={0.5}>
                <div className="test-item-ref-side">
                  <div className="test-item-ref-side-title">current note</div>
                  {stateRef.currentItem ? (
                    <div className="test-item-ref-current-card">
                      <NoteRefCard
                        data={{
                          titleText: stateRef.currentItem.name || stateRef.currentItem.path,
                          pathText: stateRef.currentItem.path,
                          lineItems: currentForwardLineItems,
                          emptyText: 'no forward link line',
                        }}
                        config={{
                          isMentionClickable: !isBusy,
                        }}
                        onEvent={(eventType, eventData) => {
                          if (eventType === 'mentionClick') {
                            const refItem = (eventData?.mentionItem as { data?: NoteRefItem } | undefined)?.data
                            if (refItem) {
                              void vaultStore.requestJumpNoteRef(itemSelected.vaultId, refItem)
                            }
                          }
                        }}
                      />
                    </div>
                  ) : (
                    <div className="test-item-ref-empty">load one note</div>
                  )}
                </div>
                <div className="test-item-ref-side test-item-ref-link-side">
                  <div className="test-item-ref-link-section">
                    <div className="test-item-ref-side-title">forward links</div>
                    <NoteRefList
                      data={{
                        refItems: stateRef.forwardItems,
                        emptyText: 'no forward link',
                      }}
                      config={{
                        isJumpEnabled: !isBusy,
                        jumpText: 'Jump',
                      }}
                      onEvent={(eventType, eventData) => {
                        if (eventType === 'refJump') {
                          void vaultStore.requestJumpNoteRef(itemSelected.vaultId, eventData?.refItem as NoteRefItem)
                        }
                      }}
                    />
                  </div>
                  <div className="test-item-ref-link-section">
                    <div className="test-item-ref-side-title">backlinks</div>
                    <NoteRefList
                      data={{
                        refItems: stateRef.backlinkItems,
                        emptyText: 'no backlink',
                        highlightTerms: currentTerms,
                      }}
                      config={{
                        isJumpEnabled: !isBusy,
                        jumpText: 'Jump',
                      }}
                      onEvent={(eventType, eventData) => {
                        if (eventType === 'refJump') {
                          void vaultStore.requestJumpNoteRef(itemSelected.vaultId, eventData?.refItem as NoteRefItem)
                        }
                      }}
                    />
                  </div>
                </div>
              </PanelDual>
            </div>
          </>
        )}
      </div>
    </div>
  )
})

const objSearchModeItems: ObjSearchModeItem[] = [
  { modeId: 'note', labelText: 'note' },
  { modeId: 'nonNoteFile', labelText: 'non-note file' },
  { modeId: 'file', labelText: 'file' },
  { modeId: 'dir', labelText: 'dir' },
  { modeId: 'all', labelText: 'all' },
]

function buildPathData(pathText: string) {
  const segments = `${pathText || ''}`.split('/').filter(Boolean).map((name) => ({ name }))
  return { segments }
}

function buildPathText(pathData: { segments?: Array<{ name?: string }> }) {
  const segments = (pathData.segments || []).map((segment) => `${segment.name || ''}`.trim()).filter(Boolean)
  return segments.length > 0 ? `/${segments.join('/')}` : ''
}

function getRefHighlightTerms(noteItem: NoteRefItem | null) {
  const pathParts = `${noteItem?.path || ''}`.split('/').filter(Boolean)
  return [
    noteItem?.name || '',
    pathParts[pathParts.length - 1] || '',
  ].map((term) => `${term || ''}`.trim()).filter(Boolean)
}

function isSearchResultNoteLike(resultItem: SearchResultItem | undefined) {
  return resultItem?.isNote === true || /\.(md|markdown)$/i.test(`${resultItem?.path || resultItem?.name || ''}`)
}

function buildCurrentForwardLineItems(refItems: NoteRefItem[]): NoteRefLineItem[] {
  const itemByLineKey: Record<string, NoteRefLineItem> = {}
  const keyItems: string[] = []
  refItems.forEach((refItem) => {
    refItem.lineItems.forEach((lineItem, index) => {
      const lineKey = `${lineItem.lineNo ?? index}-${lineItem.lineText || lineItem.linkText}`
      if (!itemByLineKey[lineKey]) {
        itemByLineKey[lineKey] = {
          lineNo: lineItem.lineNo,
          lineText: lineItem.lineText || lineItem.linkText,
          linkText: lineItem.linkText,
          mentionItems: [],
        }
        keyItems.push(lineKey)
      }
      itemByLineKey[lineKey].mentionItems?.push({
        mentionId: `${refItem.objId}-${lineItem.lineNo ?? index}-${lineItem.linkText}`,
        mentionText: lineItem.linkText || refItem.name || refItem.path,
        labelText: refItem.path || refItem.name,
        data: refItem,
      })
    })
  })
  return keyItems
    .map((lineKey) => itemByLineKey[lineKey])
    .sort((itemA, itemB) => Number(itemA.lineNo ?? 0) - Number(itemB.lineNo ?? 0))
}

export default TestRef
