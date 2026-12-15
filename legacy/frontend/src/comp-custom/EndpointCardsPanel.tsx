import { EndpointCard } from '@wwf971/react-comp-misc'
import './EndpointCardsPanel.css'

export type EndpointCardPanelItem = {
  key: string
  label: string
  keyValues: { key: string; value: string }[]
  isConnected: boolean
  isInError: boolean
  isCurrent: boolean
  errorMessage: string
}

type EndpointCardsPanelProps = {
  items: EndpointCardPanelItem[]
  isLoading?: boolean
  isSwitching?: boolean
  isTesting?: boolean
  testingKey?: string
  onTest?: (key: string) => void | Promise<unknown>
  onSwitch?: (key: string) => void | Promise<unknown>
}

const EndpointCardsPanel = ({
  items = [],
  isLoading = false,
  isSwitching = false,
  isTesting = false,
  testingKey = '',
  onTest,
  onSwitch,
}: EndpointCardsPanelProps) => {
  return (
    <div className="endpoint-cards-panel-root">
      <div className="endpoint-cards-panel-list">
        {items.length > 0 ? (
          items.map((item) => (
            <div key={item.key} className="endpoint-cards-panel-item">
              <EndpointCard
                data={{
                  id: item.key,
                  titleText: item.label,
                  keyValues: item.keyValues,
                  statusTagText: item.isCurrent ? 'current' : '',
                  errorMessage: item.errorMessage,
                }}
                config={{
                  isSelected: item.isCurrent,
                  isLocked: isLoading || isSwitching || isTesting,
                  actionItems: [
                    {
                      id: 'switch',
                      labelText: isSwitching && !item.isCurrent ? 'Switching' : 'Switch',
                      isDisabled: item.isCurrent || isLoading || isSwitching || isTesting,
                    },
                    {
                      id: 'test',
                      labelText: isTesting && testingKey === item.key ? 'Testing' : 'Test',
                      isDisabled: isLoading || isSwitching || isTesting,
                    },
                  ],
                }}
                onEvent={(eventType, eventData) => {
                  if (eventType === 'action' && eventData?.actionId === 'switch') {
                    void onSwitch?.(item.key)
                    return
                  }
                  if (eventType === 'action' && eventData?.actionId === 'test') {
                    void onTest?.(item.key)
                  }
                }}
              />
            </div>
          ))
        ) : (
          <div className="endpoint-cards-panel-empty">No endpoint configured</div>
        )}
      </div>
    </div>
  )
}

export default EndpointCardsPanel
