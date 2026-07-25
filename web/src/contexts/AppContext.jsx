/**
 * AppContext — 兼容层
 * 重新导出拆分后的 HistoryContext, TagsContext
 * 保持 useApp 和 HISTORY_TYPES 的向后兼容
 */
import { useHistory, HISTORY_TYPES } from './HistoryContext'
import { useTags } from './TagsContext'

export { HISTORY_TYPES }

// 兼容旧的 useApp() 调用
export function useApp() {
  const history = useHistory()
  const tags = useTags()

  return {
    // 历史
    history: history.history,
    addHistory: history.addHistory,
    deleteHistory: history.deleteHistory,
    clearHistory: history.clearHistory,
    getHistoryByType: history.getHistoryByType,
    // 标签
    customTags: tags.customTags,
    addCustomTag: tags.addCustomTag,
    deleteCustomTag: tags.deleteCustomTag,
    updateCustomTag: tags.updateCustomTag,
    resetTags: tags.resetTags,
    DEFAULT_TAGS: tags.DEFAULT_TAGS,
  }
}

// 兼容旧的 AppProvider — 组合三个 Provider
import { HistoryProvider } from './HistoryContext'
import { TagsProvider } from './TagsContext'

export function AppProvider({ children }) {
  return (
    <HistoryProvider>
      <TagsProvider>
          {children}
        </TagsProvider>
    </HistoryProvider>
  )
}
