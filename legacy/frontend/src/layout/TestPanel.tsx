import { useEffect } from 'react'
import { observer } from 'mobx-react-lite'
import { PanelDual, ItemTree } from '@wwf971/react-comp-misc'
import { testItemByKey, testItems } from '../test-items/testRegistry'
import { uiStore } from '../store/appStore'
import './TestPanel.css'

const sideTreeItems = testItems.map((item) => ({
  key: item.key,
  label: item.label,
  description: item.description,
  nodeType: 'item',
}))

const TestPanel = observer(() => {
  const testItemSelected = testItemByKey[uiStore.testItemKeySelected] ?? testItems[0]
  const TestComponent = testItemSelected?.component

  useEffect(() => {
    void testItemSelected?.initialize?.()
  }, [testItemSelected?.key])

  return (
    <div className="test-panel-root">
      <PanelDual orientation="vertical" initialWidth={280}>
        <div className="test-panel-side">
          <ItemTree
            data={{
              items: sideTreeItems,
              selectedItemKey: uiStore.testItemKeySelected,
            }}
            config={{
              searchPlaceholder: 'Search test items...',
              titleText: 'Test Items',
            }}
            onEvent={(eventType, eventData) => {
              if (eventType !== 'itemSelect') return
              const itemData = (eventData as { itemData?: { key?: string } } | undefined)?.itemData
              const itemKey = `${itemData?.key ?? ''}`.trim()
              if (!itemKey || !testItemByKey[itemKey]) return
              uiStore.setTestItemKeySelected(itemKey)
            }}
          />
        </div>
        <div className="test-panel-main">
          <div className="test-panel-main-title">{testItemSelected?.label ?? ''}</div>
          <div className="test-panel-main-desc">{testItemSelected?.description ?? ''}</div>
          <div className="test-panel-main-content">{TestComponent ? <TestComponent /> : null}</div>
        </div>
      </PanelDual>
    </div>
  )
})

export default TestPanel
