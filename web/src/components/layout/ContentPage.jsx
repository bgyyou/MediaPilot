import { motion } from 'framer-motion'
/**
 * 内容页组件
 *
 * 包含 Header、Tabs 标签导航和页面内容切换
 *
 * keep-alive：访问过的 tab 保持挂载（display:none 隐藏），
 * 切换 tab 不丢页面状态（搜索关键词、生成结果、剪辑进度等）。
 */
import { useEffect, useState } from 'react'
import Header from './Header'
import Tabs from './Tabs'
import Footer from '../Footer'

import HotSearchPage from '../../pages/insight/HotSearchPage'
import CopywritingPage from '../../pages/content/CopywritingPage'
import ShootScriptPage from '../../pages/content/ShootScriptPage'
import SubscriptionPage from '../../pages/content/SubscriptionPage'
import ContentLibraryPage from '../../pages/content/ContentLibraryPage'
import TopicHistoryPage from '../../pages/content/TopicHistoryPage'
import TranscriptionPage from '../../pages/content/TranscriptionPage'
import VideoAnalysisPage from '../../pages/content/VideoAnalysisPage'
import VideoEditPage from '../../pages/content/VideoEditPage'
import AnalyticsPage from '../../pages/insight/AnalyticsPage'
import SettingsPage from '../../pages/SettingsPage'

const PAGE_COMPONENTS = {
  'trending': HotSearchPage,
  'copywriting': CopywritingPage,
  'shoot-script': ShootScriptPage,
  'subscription': SubscriptionPage,
  'content-library': ContentLibraryPage,
  'topic-history': TopicHistoryPage,
  'transcription': TranscriptionPage,
  'video-analysis': VideoAnalysisPage,
  'video-edit': VideoEditPage,
  'analytics': AnalyticsPage,
  'settings': SettingsPage,
}

export default function ContentPage({ tabs, activeTab, onTabChange, currentUser, onLoginClick, onLogout, onLogoClick }) {
  // 记录访问过的 tab：懒挂载，未访问的不渲染（避免进页面就全量发请求）
  const [visited, setVisited] = useState(() => new Set([activeTab]))
  useEffect(() => {
    setVisited((prev) => (prev.has(activeTab) ? prev : new Set([...prev, activeTab])))
  }, [activeTab])

  // 监听自定义标签页切换事件
  useEffect(() => {
    const handleTabChange = (e) => {
      onTabChange(e.detail)
    }
    window.addEventListener('tab-change', handleTabChange)
    return () => window.removeEventListener('tab-change', handleTabChange)
  }, [onTabChange])

  const knownTab = activeTab in PAGE_COMPONENTS

  return (
    <div className="content-page" style={{
      background: 'var(--page-gradient)',
      minHeight: '100vh',
    }}>
      <Header currentUser={currentUser} onLoginClick={onLoginClick} onLogout={onLogout} onLogoClick={onLogoClick} />

      <Tabs tabs={tabs} activeTab={activeTab} onTabChange={onTabChange} />

      <motion.div
        className="page-content"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.2 }}
        style={{ padding: '120px 24px' }}
      >
        {Object.entries(PAGE_COMPONENTS).map(([tabId, PageComponent]) => {
          if (!visited.has(tabId)) return null
          return (
            // key 稳定 → 组件不卸载，state 全保留（keep-alive 核心）
            <div key={tabId} style={{ display: tabId === activeTab ? 'block' : 'none' }}>
              <PageComponent />
            </div>
          )
        })}

        {!knownTab && (
          <div style={{
            maxWidth: '800px',
            margin: '0 auto',
            padding: '48px 24px',
          }}>
            <div className="card">
              <h2 style={{
                fontSize: '18px',
                fontWeight: '600',
                marginBottom: '16px',
              }}>
                功能开发中
              </h2>
              <p style={{
                fontSize: '14px',
                color: 'var(--text-secondary)',
              }}>
                该功能正在开发中，敬请期待！
              </p>
            </div>
          </div>
        )}
      </motion.div>

      <Footer />
    </div>
  )
}
