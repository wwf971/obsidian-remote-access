import { useEffect } from 'react'
import { observer } from 'mobx-react-lite'
import { MessageBar } from '@wwf971/react-comp-misc'
import SidePanel from '../layout/SidePanel'
import MainPanel from '../layout/MainPanel'
import { buildMessageBarItems } from '../comp-custom/messageBarItems'
import { mainWorkspaceStore } from '../store/mainWorkspaceStore'
import '../layout/MainLayout.css'

const MainPage = observer(() => {
  useEffect(() => {
    void mainWorkspaceStore.requestInitialize()
  }, [])

  return (
    <div className="main-workspace-root">
      <MessageBar
        data={{
          messageState: {
            status: mainWorkspaceStore.messageStatus,
            messageText: mainWorkspaceStore.messageText,
          },
          idleText: 'workspace ready',
          contentItems: buildMessageBarItems(mainWorkspaceStore.messageText, 'workspace ready'),
        }}
        config={{
          isBusy: mainWorkspaceStore.isInitializing,
          isOneLine: true,
          isPersistent: true,
          heightSize: 'sm',
          scrollLeft: mainWorkspaceStore.messageScrollLeft,
        }}
        onEvent={(eventType, eventData) => {
          if (eventType === 'dismissMessageRequest') {
            mainWorkspaceStore.dismissMessage()
          }
          if (eventType === 'scrollLeftChangeRequest') {
            mainWorkspaceStore.setMessageScrollLeft(Number(eventData?.scrollLeft ?? 0))
          }
        }}
      />
      <div className="app-layout">
        <SidePanel />
        <MainPanel />
      </div>
    </div>
  )
})

export default MainPage
