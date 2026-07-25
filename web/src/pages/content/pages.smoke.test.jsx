import { render } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { HotTopicProvider } from '../../contexts/HotTopicContext.jsx'
import VideoEditPage from './VideoEditPage'
import CopywritingPage from './CopywritingPage'
import ShootScriptPage from './ShootScriptPage'

// 渲染冒烟测试：防止"页面组件 render 即抛错"类回归
// （历史事故：VideoEditPage JSX 语法错误、CopywritingPage 缺失 useHotTopic import）

// API 层走 fetch，jsdom 环境下必然失败 —— mock 掉避免噪声
vi.mock('../../services/copywriting', () => ({
  copywritingService: {
    getPersonas: vi.fn().mockResolvedValue({ success: true, data: { personas: [] } }),
  },
}))

function renderWithProviders(ui) {
  return render(<HotTopicProvider>{ui}</HotTopicProvider>)
}

describe('页面渲染冒烟', () => {
  it('VideoEditPage 渲染不抛错', () => {
    const { container } = renderWithProviders(<VideoEditPage />)
    expect(container.textContent).toContain('AI 视频剪辑')
  })

  it('CopywritingPage 渲染不抛错', () => {
    const { container } = renderWithProviders(<CopywritingPage />)
    expect(container.textContent).toContain('口播文案')
  })

  it('ShootScriptPage 渲染不抛错', () => {
    const { container } = renderWithProviders(<ShootScriptPage />)
    expect(container.firstChild).toBeTruthy()
  })
})
