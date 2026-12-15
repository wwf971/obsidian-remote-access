import { observer } from 'mobx-react-lite'
import { NavLink } from 'react-router-dom'
import { AuthStatusButton } from '@wwf971/react-comp-misc'
import { APP_PATH } from '../config/appPath'
import { authStore } from '../store/appStore'
import './Header.css'

const Header = observer(() => {
  return (
    <div className="app-header-root">
      <div className="app-header-title">obsidian access smb</div>
      <div className="app-header-spacer" />
      <NavLink
        className={({ isActive }) => `app-header-link ${isActive ? 'is-active' : ''}`}
        to={APP_PATH.TEST}
      >
        test
      </NavLink>
      <NavLink
        className={({ isActive }) => `app-header-link ${isActive ? 'is-active' : ''}`}
        to={APP_PATH.MAIN}
      >
        main
      </NavLink>
      <AuthStatusButton
        data={{
          isLoggedIn: authStore.isLoggedIn,
          username: authStore.username,
        }}
        config={{
          buttonClassName: 'app-header-link',
          menuAlign: 'right',
          minWidth: 170,
        }}
        onEvent={(eventType) => {
          if (eventType === 'go-login') {
            authStore.goToLoginPage()
          }
          if (eventType === 'sign-out') {
            void authStore.logout()
          }
        }}
      />
    </div>
  )
})

export default Header
