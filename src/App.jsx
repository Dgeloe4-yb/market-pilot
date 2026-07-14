import { Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { useEffect } from 'react'
import NavBar from './components/NavBar.jsx'
import Footer from './components/Footer.jsx'
import Home from './pages/Home.jsx'
import Research from './pages/Research.jsx'
import Account from './pages/Account.jsx'
import Settings from './pages/Settings.jsx'
import ReportView from './pages/ReportView.jsx'
import Solutions from './pages/Solutions.jsx'
import Tech from './pages/Tech.jsx'
import Login from './pages/Login.jsx'
import Register from './pages/Register.jsx'
import Forgot from './pages/Forgot.jsx'
import RequireAuth from './components/RequireAuth.jsx'
import DotField from './components/DotField.jsx'
import ContactFloat from './components/ContactFloat.jsx'

function SiteLayout({ children }) {
  return (
    <div className="relative flex min-h-full flex-col">
      {/* 全站统一点阵背景(1:1 复刻 React Bits DotField,Digital Blue) */}
      <div className="pointer-events-none fixed inset-0 z-0">
        <DotField className="h-full w-full" />
      </div>
      <div className="relative z-10 flex min-h-full flex-col">
        <NavBar />
        <main className="flex-1">{children}</main>
        <Footer />
      </div>
      <ContactFloat />
    </div>
  )
}

function ScrollTop() {
  const { pathname } = useLocation()
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])
  return null
}

export default function App() {
  return (
    <>
      <ScrollTop />
      <Routes>
        <Route path="/" element={<SiteLayout><Home /></SiteLayout>} />
        <Route path="/solutions" element={<SiteLayout><Solutions /></SiteLayout>} />
        <Route path="/tech" element={<SiteLayout><Tech /></SiteLayout>} />
        <Route path="/account" element={<RequireAuth><SiteLayout><Account /></SiteLayout></RequireAuth>} />
        <Route path="/settings" element={<RequireAuth><SiteLayout><Settings /></SiteLayout></RequireAuth>} />
        {/* Research workbench owns the whole viewport */}
        <Route path="/research" element={<RequireAuth><Research /></RequireAuth>} />
        {/* 历史报告 1:1 回放，复用 Research 的回放模式，同样占满视口 */}
        <Route path="/report/:id" element={<RequireAuth><ReportView /></RequireAuth>} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/forgot" element={<Forgot />} />
        {/* unknown paths (incl. removed /pricing) → home */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  )
}
