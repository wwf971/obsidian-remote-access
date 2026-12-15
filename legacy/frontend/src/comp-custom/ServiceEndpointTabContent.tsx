import { observer } from 'mobx-react-lite'
import { MessageBar } from '@wwf971/react-comp-misc'
import EndpointCardsPanel, { type EndpointCardPanelItem } from './EndpointCardsPanel'
import type { EndpointMessageStatus } from '../store/serviceStore'
import { buildMessageBarItems } from './messageBarItems'
import './ServiceEndpointTabContent.css'

type ServiceEndpointTabContentProps = {
  descriptionText: string
  items: EndpointCardPanelItem[]
  currentKey: string
  messageStatus: EndpointMessageStatus
  messageText: string
  isLoading: boolean
  isSwitching: boolean
  isTesting: boolean
  testingKey: string
  onRefresh: () => void | Promise<unknown>
  onTest: (key: string) => Promise<{ ok: boolean; message?: string }>
  onSwitch: (key: string) => Promise<{ ok: boolean; message?: string }>
  onDismissMessage: () => void
}

const ServiceEndpointTabContent = observer(({
  descriptionText,
  items,
  currentKey,
  messageStatus,
  messageText,
  isLoading,
  isSwitching,
  isTesting,
  testingKey,
  onRefresh,
  onTest,
  onSwitch,
  onDismissMessage,
}: ServiceEndpointTabContentProps) => {
  const isBusy = isLoading || isSwitching || isTesting
  const isTestLocked = isBusy || !currentKey

  return (
    <div className="service-endpoint-tab-root">
      <div className="service-endpoint-tab-desc">{descriptionText}</div>
      <MessageBar
        data={{
          messageState: {
            status: messageStatus,
            messageText,
          },
          idleText: 'ready',
          contentItems: buildMessageBarItems(messageText, 'ready'),
        }}
        config={{
          isBusy,
          isOneLine: true,
          isPersistent: true,
        }}
        onEvent={(eventType) => {
          if (eventType === 'dismissMessageRequest') {
            onDismissMessage()
          }
        }}
      />
      <div className="ui-control-btn-group service-endpoint-tab-control-row">
        <button
          type="button"
          className="ui-control-btn"
          disabled={isLoading || isSwitching}
          onClick={() => {
            void onRefresh()
          }}
        >
          Refresh
        </button>
        <button
          type="button"
          className="ui-control-btn"
          disabled={isTestLocked}
          onClick={() => {
            if (!currentKey) return
            void onTest(currentKey)
          }}
        >
          Test Current Connection
        </button>
      </div>
      <EndpointCardsPanel
        items={items}
        isLoading={isLoading}
        isSwitching={isSwitching}
        isTesting={isTesting}
        testingKey={testingKey}
        onTest={onTest}
        onSwitch={onSwitch}
      />
    </div>
  )
})

export default ServiceEndpointTabContent
