/**
 * MediaPilot 主应用组件
 *
 * 职责：
 * - 管理全局状态（登录、主题）
 * - 路由：`/` = Hero 落地页，`/:tabId` = ContentPage 功能页（见 routes/route_paths.js）
 * - 处理跨页跳转事件和登录弹窗
 */
import { useState, useEffect } from 'react'
import { AnimatePresence } from 'framer-motion'
import { Routes, Route, Navigate, useNavigate, useParams, useLocation } from 'react-router-dom'

import HeroSection from './pages/HeroSection'
import ContentPage from './components/layout/ContentPage'
import LoginPage from './pages/LoginPage'
import AIChat from './components/ai/AIChat'
import Toast from './components/common/Toast'

import TABS, { ROUTE_PATHS } from './routes'
import { getCurrentUser, fetchCurrentUser, logout } from './services/auth'
import { useHotTopic } from './contexts/HotTopicContext.jsx'

const VALID_TABS = Object.values(ROUTE_PATHS)

/**
 * 功能页路由：tabId 必须命中 ROUTE_PATHS，否则重定向回落地页
 */
function ContentRoute({ currentUser, onLoginClick, onLogout }) {
  const { tabId } = useParams()
  const navigate = useNavigate()

  if (!VALID_TABS.includes(tabId)) {
    return <Navigate to="/" replace />
  }

  return (
    <ContentPage
      tabs={TABS}
      activeTab={tabId}
      onTabChange={(tab) => navigate(`/${tab}`)}
      currentUser={currentUser}
      onLoginClick={onLoginClick}
      onLogout={onLogout}
      onLogoClick={() => {
        navigate('/')
        window.scrollTo({ top: 0, behavior: 'smooth' })
      }}
    />
  )
}

function App() {
  const [currentUser, setCurrentUser] = useState(() => getCurrentUser())
  const [showLoginModal, setShowLoginModal] = useState(false)
  const navigate = useNavigate()
  const location = useLocation()
  const { setActiveHotTopic } = useHotTopic()

  // 挂载时拉取最新用户信息（配额余额等），让 Header 显示真实余额
  useEffect(() => {
    if (!currentUser) return
    fetchCurrentUser().then((fresh) => {
      if (fresh) setCurrentUser(fresh)
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // C1: 监听跨页面跳转事件（带 hot topic 数据）—— 热点卡点"去生成文案/脚本"触发
  useEffect(() => {
    const handler = (e) => {
      const { tab, hotTopic } = e.detail || {}
      if (!tab) return
      if (hotTopic) {
        setActiveHotTopic(hotTopic)
      }
      navigate(`/${tab}`)
    }
    window.addEventListener('tab-change-with-data', handler)
    return () => window.removeEventListener('tab-change-with-data', handler)
  }, [navigate, setActiveHotTopic])

  const handleLogin = (user) => {
    setCurrentUser(user)
    if (user.isAdmin) {
      import('./services/api').then(({ setAIEnabled }) => {
        setAIEnabled(true)
      })
    }
  }

  const handleLogout = () => {
    logout()
    setCurrentUser(null)
    import('./services/api').then(({ setAIEnabled }) => {
      setAIEnabled(false)
    })
  }

  return (
    <div className="app">
      <AnimatePresence mode="wait">
        <Routes location={location} key={location.pathname === '/' ? 'hero' : 'content'}>
          <Route
            path="/"
            element={
              <HeroSection
                currentUser={currentUser}
                onLoginClick={() => setShowLoginModal(true)}
                onFeatureClick={(tabId) => navigate(`/${tabId}`)}
              />
            }
          />
          <Route
            path="/:tabId"
            element={
              <ContentRoute
                currentUser={currentUser}
                onLoginClick={() => setShowLoginModal(true)}
                onLogout={handleLogout}
              />
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AnimatePresence>

      {/* 登录弹窗 */}
      <AnimatePresence>
        {showLoginModal && (
          <div
            className="modal-overlay"
            onClick={() => setShowLoginModal(false)}
            style={{
              background: 'rgba(0, 0, 0, 0.3)',
              backdropFilter: 'blur(20px) saturate(180%)',
              WebkitBackdropFilter: 'blur(20px) saturate(180%)',
            }}
          >
            <div
              className="modal-content"
              onClick={(e) => e.stopPropagation()}
              style={{
                background: 'var(--bg-primary)',
                border: 'none',
                borderRadius: '16px',
                boxShadow: 'rgba(0,0,0,0.12) 0px 8px 24px 0px',
              }}
            >
              <div
                className="modal-header"
                style={{
                  borderBottom: '1px solid rgba(0,0,0,0.06)',
                }}
              >
                <h2 className="modal-title">登录</h2>
                <button
                  className="modal-close"
                  onClick={() => setShowLoginModal(false)}
                  style={{
                    width: '32px',
                    height: '32px',
                    borderRadius: '50%',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    background: 'transparent',
                    border: 'none',
                    color: 'var(--text-tertiary)',
                    fontSize: '16px',
                    cursor: 'pointer',
                    transition: 'opacity 0.2s ease',
                  }}
                  onMouseEnter={(e) => e.currentTarget.style.opacity = '0.6'}
                  onMouseLeave={(e) => e.currentTarget.style.opacity = '1'}
                >
                  ✕
                </button>
              </div>
              <div className="modal-body">
                <LoginPage
                  onLogin={(user) => {
                    handleLogin(user)
                    setShowLoginModal(false)
                  }}
                  onClose={() => setShowLoginModal(false)}
                />
              </div>
            </div>
          </div>
        )}
      </AnimatePresence>

      <AIChat />
      <Toast />
    </div>
  )
}

export default App
