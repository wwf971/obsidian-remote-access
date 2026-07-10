import { observer } from 'mobx-react-lite'
import { TabsOnTop, TabsOnTopTab } from '@wwf971/react-comp-misc'
import './MainLayout.css'

const MainPanel = observer(() => {
  return (
    <section className="main-panel-root">
      <TabsOnTop defaultTab="welcome">
        <TabsOnTopTab label="welcome">
          <div className="main-panel-tab-body">main tabs will open notes and assets here</div>
        </TabsOnTopTab>
      </TabsOnTop>
    </section>
  )
})

export default MainPanel
