import { Link } from 'react-router-dom'

function Footer() {
  const scrollToTop = () => {
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  return (
    <footer className="footer">
      <div className="footer-content">
        <div className="footer-grid">
          {/* 品牌信息 */}
          <div className="footer-brand">
            <div className="footer-logo">
              <span className="footer-logo-icon">🚀</span>
              <span className="footer-logo-text">MediaPilot</span>
            </div>
            <p className="footer-desc">
              在AI的时代里，营销自己成为了最重要的能力。
            </p>
          </div>

          {/* 产品（真实路由） */}
          <div className="footer-section">
            <h4 className="footer-title">产品</h4>
            <ul className="footer-links">
              <li><Link to="/trending">热点搜索</Link></li>
              <li><Link to="/copywriting">口播文案</Link></li>
              <li><Link to="/shoot-script">拍摄脚本</Link></li>
              <li><Link to="/video-edit">AI 剪辑</Link></li>
            </ul>
          </div>

          {/* 工作流 */}
          <div className="footer-section">
            <h4 className="footer-title">工作流</h4>
            <ul className="footer-links">
              <li><Link to="/subscription">话题订阅</Link></li>
              <li><Link to="/content-library">内容库</Link></li>
              <li><Link to="/transcription">智能转录</Link></li>
              <li><Link to="/analytics">数据分析</Link></li>
            </ul>
          </div>
        </div>

        <div className="footer-bottom">
          <div className="footer-bottom-left">
            <p>© 2026 MediaPilot. All rights reserved.</p>
          </div>
          <div className="footer-bottom-right">
            <button onClick={scrollToTop} className="back-to-top" title="回到顶部">
              ↑ 回到顶部
            </button>
          </div>
        </div>
      </div>
    </footer>
  )
}

export default Footer
