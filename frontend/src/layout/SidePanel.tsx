import { useEffect, useMemo, useState } from 'react'
import { observer } from 'mobx-react-lite'
import { TreeView } from '@wwf971/react-comp-misc'
import { getObsidianAccessPointSourceLabel, vaultStore } from '../store/vaultStore'
import './MainLayout.css'

const SidePanel = observer(() => {
  const TreeViewComp = TreeView as any
  const [isRootExpanded, setIsRootExpanded] = useState(true)

  useEffect(() => {
    void vaultStore.initializeTestItem('2a')
  }, [])

  const treeData = useMemo(() => {
    const accessPointIds = vaultStore.obsidianAccessPointItems.map((item) => `obsidianAccessPoint:${item.vaultId}`)
    const itemDataById: Record<string, any> = {
      obsidianAccessPoints: {
        id: 'obsidianAccessPoints',
        text: `Obsidian Access Points (${vaultStore.obsidianAccessPointItems.length})`,
        isLeaf: false,
        isExpanded: isRootExpanded,
        childrenIds: accessPointIds,
        childrenLoadState: vaultStore.getTestState('2a').isLoadingAccessPoints ? 'loading' : 'loaded',
      },
    }
    vaultStore.obsidianAccessPointItems.forEach((item) => {
      itemDataById[`obsidianAccessPoint:${item.vaultId}`] = {
        id: `obsidianAccessPoint:${item.vaultId}`,
        text: `${item.name} [${getObsidianAccessPointSourceLabel(item)}]`,
        isLeaf: true,
        isExpanded: false,
        childrenIds: [],
        childrenLoadState: 'loaded',
        vaultId: item.vaultId,
      }
    })
    return {
      itemRootIds: ['obsidianAccessPoints'],
      itemDataById,
    }
  }, [
    isRootExpanded,
    vaultStore.obsidianAccessPointItems,
    vaultStore.getTestState('2a').isLoadingAccessPoints,
  ])

  return (
    <div className="side-panel-root">
      <div className="side-panel-title">vault tree</div>
      <TreeViewComp
        data={{
          itemRootIds: treeData.itemRootIds,
          itemDataById: treeData.itemDataById,
          itemSelectedId: vaultStore.vaultIdSelected ? `obsidianAccessPoint:${vaultStore.vaultIdSelected}` : 'obsidianAccessPoints',
        }}
        onEvent={async (eventType: string, eventData: any) => {
          if (eventType === 'toggleExpand') {
            const itemId = `${eventData?.itemId ?? ''}`
            if (itemId === 'obsidianAccessPoints') {
              setIsRootExpanded(eventData?.nextIsExpanded === true)
            }
            return { code: 0 }
          }
          if (eventType !== 'itemClick') return { code: 0 }
          const itemData = eventData?.itemData
          if (itemData?.vaultId) {
            vaultStore.setVaultIdSelected(String(itemData.vaultId))
          }
          return { code: 0 }
        }}
      />
    </div>
  )
})

export default SidePanel
