import { useEffect, useRef } from 'react'
import { observer } from 'mobx-react-lite'
import { TabsOnTop, TabsOnTopTab } from '@wwf971/react-comp-misc'
import { SmbImagePreview, SmbMarkdownTextEditor } from '@wwf971/file-access-smb'
import TabPathTitle from '../comp-custom/TabPathTitle'
import { mainTabStore, type MainTabItem } from '../store/mainTabStore'
import { mainWorkspaceStore } from '../store/mainWorkspaceStore'
import './MainLayout.css'

const MainPanel = observer(() => {
  const tabsRef = useRef<any>(null)

  useEffect(() => {
    if (mainTabStore.tabPseudoIdActive) {
      tabsRef.current?.switchTab(mainTabStore.tabPseudoIdActive)
    }
  }, [mainTabStore.tabPseudoIdActive, mainTabStore.tabPseudoIds.length])

  if (mainTabStore.tabItems.length === 0) {
    return (
      <div className="main-panel-root main-panel-empty">
        Select a markdown or image file from the vault tree.
      </div>
    )
  }

  return (
    <div className="main-panel-root">
      <TabsOnTop
        ref={tabsRef}
        defaultTab={mainTabStore.tabPseudoIdActive}
        allowCloseTab={true}
        allowTabReorder={true}
        lineMode="single"
        defaultKeepMounted={true}
        onTabChange={(tabPseudoId: string) => mainTabStore.setTabActive(tabPseudoId)}
        onTabClose={(tabPseudoId: string) => mainTabStore.closeTab(tabPseudoId)}
        onTabReorder={(tabConfigs: Array<{ key?: string }>) => {
          mainTabStore.reorderTabs(tabConfigs.map((tabConfig) => `${tabConfig.key ?? ''}`).filter(Boolean))
        }}
      >
        {mainTabStore.tabItems.map((tabItem) => (
          <TabsOnTopTab key={tabItem.tabPseudoId} tabKey={tabItem.tabPseudoId} label={tabItem.name}>
            <MainTabBody tabItem={tabItem} />
          </TabsOnTopTab>
        ))}
      </TabsOnTop>
    </div>
  )
})

const MainTabBody = observer(({ tabItem }: { tabItem: MainTabItem }) => (
  <div className="main-panel-tab-body">
    <TabPathTitle
      data={{
        path: tabItem.path,
        isEditing: tabItem.isPathEditing,
        isPending: tabItem.isRenaming,
        errorText: tabItem.renameErrorText,
      }}
      onEvent={(eventType, eventData) => {
        if (eventType === 'editStartRequest') {
          mainTabStore.beginPathEdit(tabItem.tabPseudoId)
        }
        if (eventType === 'editCancelRequest') {
          mainTabStore.cancelPathEdit(tabItem.tabPseudoId)
        }
        if (eventType === 'renameRequest') {
          return mainWorkspaceStore.requestRenameTabFile(tabItem.tabPseudoId, `${eventData?.nameNext ?? ''}`)
        }
        if (eventType === 'folderFocusRequest') {
          return mainWorkspaceStore.sideBarFocusToDir({
            vaultId: tabItem.vaultId,
            path: `${eventData?.path ?? '/'}`,
            isSelectAlso: false,
          })
        }
      }}
    />
    <div className="main-panel-preview">
      {tabItem.tabKind === 'markdown' ? (
        <SmbMarkdownTextEditor
          data={{
            contentText: tabItem.contentText,
            messageState: {
              status: tabItem.messageStatus,
              messageText: tabItem.messageText,
            },
          }}
          config={{
            isReadOnly: true,
            isBusy: tabItem.isContentLoading,
            isMarkdown: true,
            isPreviewVisible: true,
            isCloseVisible: false,
          }}
          onEvent={(eventType) => {
            if (eventType === 'dismissMessageRequest') {
              mainTabStore.dismissTabMessage(tabItem.tabPseudoId)
            }
          }}
        />
      ) : (
        <SmbImagePreview
          data={{
            imageUrl: tabItem.imageUrl,
            messageState: {
              status: tabItem.messageStatus,
              messageText: tabItem.messageText,
            },
          }}
          config={{
            isBusy: tabItem.isContentLoading,
            layoutMode: 'inline',
          }}
          onEvent={(eventType) => {
            if (eventType === 'dismissMessageRequest') {
              mainTabStore.dismissTabMessage(tabItem.tabPseudoId)
            }
          }}
        />
      )}
    </div>
  </div>
))

export default MainPanel
