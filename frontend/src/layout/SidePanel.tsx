import { useEffect, useRef } from 'react'
import { observer } from 'mobx-react-lite'
import { TreeView } from '@wwf971/react-comp-misc'
import { mainWorkspaceStore } from '../store/mainWorkspaceStore'
import { sideBarTreeStore } from '../store/sideBarTreeStore'
import './MainLayout.css'

const SidePanel = observer(() => {
  const TreeViewComp = TreeView as any
  const panelRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const itemPseudoId = sideBarTreeStore.itemPseudoIdReveal
    const panelElement = panelRef.current
    if (!itemPseudoId || !panelElement) return
    let frameId = 0
    let countAttempt = 0
    const revealItem = () => {
      const rowElement = panelElement.querySelector(`[data-tree-item-id="${CSS.escape(itemPseudoId)}"]`)
      if (rowElement instanceof HTMLElement) {
        rowElement.scrollIntoView({ block: 'nearest' })
        sideBarTreeStore.clearItemReveal(itemPseudoId)
        return
      }
      countAttempt += 1
      if (countAttempt < 4) {
        frameId = window.requestAnimationFrame(revealItem)
      }
    }
    revealItem()
    return () => window.cancelAnimationFrame(frameId)
  }, [sideBarTreeStore.itemPseudoIdReveal])

  const itemPseudoIdFocused = sideBarTreeStore.itemPseudoIdFocused

  return (
    <div className="side-panel-root" ref={panelRef}>
      <div className="side-panel-title">vault files</div>
      <div className="side-panel-tree">
      <TreeViewComp
        data={sideBarTreeStore.treeViewData}
        config={{
          indentPx: 10,
          getItemRowClassName: (itemData: any) => {
            const item = itemData?.sourceData
            return [
              item?.itemParentPseudoId ? '' : 'side-panel-tree-vault-row',
              item?.itemPseudoId === itemPseudoIdFocused ? 'side-panel-tree-focused-row' : '',
            ].filter(Boolean).join(' ')
          },
        }}
        onEvent={mainWorkspaceStore.handleTreeEvent}
      />
      </div>
    </div>
  )
})

export default SidePanel
