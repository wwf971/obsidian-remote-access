import { observer } from 'mobx-react-lite'
import { useEffect } from 'react'
import ServiceEndpointTabContent from '../comp-custom/ServiceEndpointTabContent'
import { serviceStore } from '../store/serviceStore'
import './1a-service-endpoints.css'

const TestServiceEndpoints = observer(() => {
  useEffect(() => {
    void serviceStore.requestLoadAllServiceEndpoints(true)
  }, [])

  return (
    <div className="test-item-service-endpoints-root">
      <div className="ui-page-head">
        <div className="ui-page-title">service endpoints</div>
        <div className="ui-page-desc">
          Load, test, and switch database, elasticsearch, and file-access-smb endpoints from backend config.
        </div>
      </div>

      <div className="test-item-service-endpoints-section">
        <div className="ui-area-title">1. database</div>
        <ServiceEndpointTabContent
          descriptionText="GET /database/presets, POST /database/test, POST /database/switch"
          items={serviceStore.databaseEndpointPanelItems}
          currentKey={serviceStore.endpointKeyCurrent}
          messageStatus={serviceStore.endpointMessageStatusDatabase}
          messageText={serviceStore.loadFailureMessageDatabase}
          isLoading={serviceStore.isDatabaseLoading}
          isSwitching={serviceStore.isDatabaseSwitching}
          isTesting={serviceStore.isDatabaseTesting}
          testingKey={serviceStore.testingDatabaseKey}
          onRefresh={() => serviceStore.requestLoadDatabases(true)}
          onTest={(key) => serviceStore.requestTestDatabase(key)}
          onSwitch={(key) => serviceStore.requestSwitchDatabase(key)}
          onDismissMessage={() => serviceStore.dismissEndpointMessageDatabase()}
        />
      </div>

      <hr className="ui-divider" />

      <div className="test-item-service-endpoints-section">
        <div className="ui-area-title">2. elasticsearch</div>
        <ServiceEndpointTabContent
          descriptionText="GET /elasticsearch/presets, POST /elasticsearch/test, POST /elasticsearch/switch"
          items={serviceStore.elasticsearchEndpointPanelItems}
          currentKey={serviceStore.endpointKeyElasticsearchCurrent}
          messageStatus={serviceStore.endpointMessageStatusElasticsearch}
          messageText={serviceStore.loadFailureMessageElasticsearch}
          isLoading={serviceStore.isElasticsearchLoading}
          isSwitching={serviceStore.isElasticsearchSwitching}
          isTesting={serviceStore.isElasticsearchTesting}
          testingKey={serviceStore.testingElasticsearchKey}
          onRefresh={() => serviceStore.requestLoadElasticsearch(true)}
          onTest={(key) => serviceStore.requestTestElasticsearch(key)}
          onSwitch={(key) => serviceStore.requestSwitchElasticsearch(key)}
          onDismissMessage={() => serviceStore.dismissEndpointMessageElasticsearch()}
        />
      </div>

      <hr className="ui-divider" />

      <div className="test-item-service-endpoints-section">
        <div className="ui-area-title">3. file-access-smb</div>
        <ServiceEndpointTabContent
          descriptionText="GET /file-access-smb/presets, POST /file-access-smb/test, POST /file-access-smb/switch"
          items={serviceStore.fileAccessSmbEndpointPanelItems}
          currentKey={serviceStore.endpointKeyFileAccessSmbCurrent}
          messageStatus={serviceStore.endpointMessageStatusFileAccessSmb}
          messageText={serviceStore.loadFailureMessageFileAccessSmb}
          isLoading={serviceStore.isFileAccessSmbLoading}
          isSwitching={serviceStore.isFileAccessSmbSwitching}
          isTesting={serviceStore.isFileAccessSmbTesting}
          testingKey={serviceStore.testingFileAccessSmbKey}
          onRefresh={() => serviceStore.requestLoadFileAccessSmb(true)}
          onTest={(key) => serviceStore.requestTestFileAccessSmb(key)}
          onSwitch={(key) => serviceStore.requestSwitchFileAccessSmb(key)}
          onDismissMessage={() => serviceStore.dismissEndpointMessageFileAccessSmb()}
        />
      </div>
    </div>
  )
})

export default TestServiceEndpoints
