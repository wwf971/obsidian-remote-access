import { observer } from 'mobx-react-lite'
import AssetReferencePanel from '../comp-custom/AssetReferencePanel'
import { getObsidianAccessPointSourceLabel, vaultStore } from '../store/vaultStore'
import './4-asset.css'

const TestAsset = observer(() => {
  const testState = vaultStore.getTestState('4')
  const accessPoints = vaultStore.obsidianAccessPointItems
  const itemSelected = vaultStore.accessPointSelected
  const stateAsset = itemSelected ? vaultStore.getAssetSearchState(itemSelected.vaultId) : null
  const assetItems = stateAsset
    ? stateAsset.assetIds
      .map((assetId) => stateAsset.assetItemsById[assetId])
      .filter((assetItem) => assetItem && (!stateAsset.isAssetReferencedOnly || Number(assetItem.referenceCount ?? 0) > 0))
    : []
  const isBusy = testState.isInitializing || testState.isLoadingAccessPoints

  return (
    <div className="test-item-asset-root">
      <div className="ui-page-head">
        <div className="ui-page-title">4. asset</div>
        <div className="ui-page-desc">
          Search indexed asset files, select one asset, then inspect markdown notes and line numbers referring to it.
        </div>
      </div>

      <div className="ui-control-btn-group test-item-asset-toolbar">
        <button
          type="button"
          className="ui-control-btn"
          disabled={isBusy}
          onClick={() => {
            void vaultStore.requestLoadObsidianAccessPoints('4')
          }}
        >
          Refresh Access Points
        </button>
        <div className="test-item-asset-toolbar-text">
          {testState.isInitializing || testState.isLoadingAccessPoints ? 'loading access points' : testState.messageText || 'ready'}
        </div>
      </div>

      <div className="test-item-asset-section">
        <div className="ui-area-title">1. access point</div>
        <div className="test-item-asset-access-list">
          {accessPoints.length === 0 ? (
            <div className="test-item-asset-empty">no access point configured</div>
          ) : accessPoints.map((item) => {
            const isSelected = item.vaultId === vaultStore.vaultIdSelected
            return (
              <button
                key={item.vaultId}
                type="button"
                className={`test-item-asset-access-btn ${isSelected ? 'is-selected' : ''}`}
                onClick={() => {
                  vaultStore.setVaultIdSelected(item.vaultId)
                }}
              >
                <span className="test-item-asset-access-name">{item.name}</span>
                <span className="test-item-asset-access-meta">
                  [{getObsidianAccessPointSourceLabel(item)}] root: {item.pathRoot}
                </span>
              </button>
            )
          })}
        </div>
      </div>

      <hr className="ui-divider" />

      <div className="test-item-asset-section">
        {!itemSelected || !stateAsset ? (
          <div className="test-item-asset-empty">select an access point</div>
        ) : (
          <AssetReferencePanel
            data={{
              titleText: '2. indexed assets and references',
              assetQueryText: stateAsset.assetQueryText,
              assetItems,
              assetObjIdSelected: stateAsset.assetObjIdSelected,
              referenceItems: stateAsset.referenceItems,
              isAssetReferencedOnly: stateAsset.isAssetReferencedOnly,
              assetControlScrollLeft: stateAsset.assetControlScrollLeft,
              isAssetMore: stateAsset.isAssetMore,
              assetCountLoaded: stateAsset.assetIds.length,
              assetMessageStatus: stateAsset.assetMessageStatus,
              assetMessageText: stateAsset.assetMessageText,
              referenceMessageStatus: stateAsset.referenceMessageStatus,
              referenceMessageText: stateAsset.referenceMessageText,
            }}
            config={{
              isAssetSearching: stateAsset.isAssetSearching,
              isReferenceLoading: stateAsset.isReferenceLoading,
            }}
            onEvent={(eventType, eventData) => {
              if (eventType === 'assetQueryChange') {
                vaultStore.setAssetQueryText(itemSelected.vaultId, `${eventData?.assetQueryText ?? ''}`)
              }
              if (eventType === 'assetSearchRequest') {
                void vaultStore.requestSearchAssets(itemSelected.vaultId)
              }
              if (eventType === 'assetNextPageRequest') {
                void vaultStore.requestSearchAssets(itemSelected.vaultId, { isNextPage: true })
              }
              if (eventType === 'assetReferencedOnlyChange') {
                vaultStore.setAssetReferencedOnly(itemSelected.vaultId, eventData?.isAssetReferencedOnly === true)
              }
              if (eventType === 'assetControlScroll') {
                vaultStore.setAssetControlScrollLeft(itemSelected.vaultId, Number(eventData?.scrollLeft ?? 0))
              }
              if (eventType === 'assetSelect') {
                const assetObjId = `${eventData?.assetObjId ?? ''}`
                vaultStore.setAssetObjIdSelected(itemSelected.vaultId, assetObjId)
                void vaultStore.requestLoadAssetReferences(itemSelected.vaultId, assetObjId)
              }
              if (eventType === 'referenceRefreshRequest') {
                void vaultStore.requestLoadAssetReferences(itemSelected.vaultId, `${eventData?.assetObjId ?? ''}`)
              }
              if (eventType === 'dismissMessageRequest') {
                vaultStore.dismissAssetSearchMessage(itemSelected.vaultId)
                vaultStore.dismissAssetReferenceMessage(itemSelected.vaultId)
              }
            }}
          />
        )}
      </div>
    </div>
  )
})

export default TestAsset
