import { useEffect } from 'react'
import { observer } from 'mobx-react-lite'
import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom'
import { Login } from '@wwf971/react-comp-misc'
import { getAppBasePath } from './appBase'
import { APP_PATH } from './config/appPath'
import Header from './layout/Header'
import MainPage from './pages/MainPage'
import TestPage from './pages/TestPage'
import { appStore, authStore } from './store/appStore'
import { vaultStore } from './store/vaultStore'
import './Router.css'

const RequireAuth = observer(function RequireAuth() {
  if (!authStore.isLoggedIn) {
    return <Navigate replace to={APP_PATH.TEST} />
  }
  return <Outlet />
})

const RootLayout = observer(function RootLayout() {
  return (
    <div className="router-root">
      <Header />
      <div className="router-content">
        <Outlet />
      </div>
    </div>
  )
})

const Router = observer(function Router() {
  useEffect(() => {
    authStore.initialize()
  }, [])

  useEffect(() => {
    if (authStore.isLoggedIn) {
      void appStore.bootstrap()
      vaultStore.connectFrontendEvent()
    }
    return () => {
      vaultStore.closeFrontendEvent()
    }
  }, [authStore.isLoggedIn, authStore.token])

  if (authStore.isInitializing) {
    return (
      <div className="router-login-root">
        <div className="router-init-text">loading</div>
      </div>
    )
  }

  if (!authStore.isLoggedIn) {
    return (
      <div className="router-login-root">
        <Login
          title="obsidian access smb login"
          data={authStore.loginData}
          onDataChangeRequest={authStore.onDataChangeRequest}
          useAuthToken={true}
          showTokenAtLogin={true}
        />
      </div>
    )
  }

  return (
    <BrowserRouter basename={getAppBasePath()}>
      <Routes>
        <Route element={<RootLayout />}>
          <Route element={<RequireAuth />}>
            <Route element={<Navigate replace to={APP_PATH.TEST} />} path="/" />
            <Route element={<TestPage />} path={APP_PATH.TEST} />
            <Route element={<MainPage />} path={APP_PATH.MAIN} />
            <Route element={<Navigate replace to={APP_PATH.TEST} />} path="*" />
          </Route>
        </Route>
      </Routes>
    </BrowserRouter>
  )
})

export default Router
