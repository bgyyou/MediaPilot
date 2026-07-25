import { useState, useCallback } from 'react'
import { toast } from '../utils/toast'
import { useRequest } from './use-request'
import { trendingService } from '../services/trending'
import { getCurrentUser } from '../services/auth'
import { useApp, HISTORY_TYPES } from '../contexts/AppContext'

const PLATFORMS_LIST = [
  { id: 'baidu', name: '百度新闻', icon: '📰' },
  { id: 'toutiao', name: '今日头条', icon: '📝' },
]

export function useHotSearch() {
  const [keyword, setKeyword] = useState('')
  const [platforms, setPlatforms] = useState(['baidu', 'toutiao'])
  const [days, setDays] = useState(7)
  const [mode, setMode] = useState('search') // 'search' 关键词搜索 | 'board' 全网热搜
  const { data, loading, error, run } = useRequest(trendingService.search)
  const { data: board, loading: boardLoading, run: runBoard } = useRequest(trendingService.hotBoard)
  const { addHistory } = useApp()
  const currentUser = getCurrentUser()

  const search = useCallback((forceRefresh = false) => {
    if (!keyword.trim()) return
    if (platforms.length === 0) return
    // 防御：onClick={search} 会把点击事件对象当 forceRefresh 传进来，
    // 它带 reactFiber 循环引用，JSON.stringify 直接炸（手动测试踩过）
    const refresh = forceRefresh === true
    run(keyword, { platforms, days, forceRefresh: refresh }).then(result => {
      addHistory(HISTORY_TYPES.HOT_SEARCH, { keyword, platforms, days, result })
    }).catch(() => {})
  }, [keyword, platforms, days, run, addHistory])

  const togglePlatform = useCallback((id) => {
    setPlatforms(prev => prev.includes(id) ? prev.filter(p => p !== id) : [...prev, id])
  }, [])

  const exportData = useCallback(async (format) => {
    if (!keyword.trim()) return
    try {
      await trendingService.export(keyword, format, { platforms, days })
    } catch (err) {
      toast.error(`导出失败: ${err.message}`)
    }
  }, [keyword, platforms, days])

  const loadHotBoard = useCallback(() => {
    runBoard().catch(() => {})
  }, [runBoard])

  return {
    keyword, setKeyword,
    platforms, togglePlatform,
    days, setDays,
    result: data, loading, error,
    search, exportData,
    mode, setMode,
    board, boardLoading, loadHotBoard,
    currentUser, platformsList: PLATFORMS_LIST,
  }
}
