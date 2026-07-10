import SidePanel from '../layout/SidePanel'
import MainPanel from '../layout/MainPanel'
import '../layout/MainLayout.css'

const MainPage = () => {
  return (
    <div className="app-layout">
      <SidePanel />
      <MainPanel />
    </div>
  )
}

export default MainPage
