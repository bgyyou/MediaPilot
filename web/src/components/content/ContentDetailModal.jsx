import { motion, AnimatePresence } from 'framer-motion'
/**
 * 内容详情弹窗组件
 */
import { useState, useEffect } from 'react'
import { contentLibraryService } from '../../services/content-library'
import ROUTE_PATHS from '../../routes/route_paths'

// 全文加载支持的类型（内容库存储的 content_type 值）
const COPYWRITING_TYPES = ['copywriting']
const SHOOT_SCRIPT_TYPES = ['shoot_script', 'script']

function ContentDetailModal({ content, relatedContents, onClose, onCopy }) {
  const [showFullContent, setShowFullContent] = useState(false)
  // 全文（口播文案 hooks+content / 拍摄脚本 shots），按 content_type 调对应端点
  const [fullContent, setFullContent] = useState(null)
  const [fullLoading, setFullLoading] = useState(false)
  const [fullError, setFullError] = useState(null)

  const isCopywriting = content && COPYWRITING_TYPES.includes(content.content_type)
  const isShootScript = content && SHOOT_SCRIPT_TYPES.includes(content.content_type)
  const supportsFullContent = isCopywriting || isShootScript

  useEffect(() => {
    if (!content || !supportsFullContent || !content.content_id) return
    let cancelled = false
    setFullContent(null)
    setFullError(null)
    setFullLoading(true)
    const fetchFull = isCopywriting
      ? contentLibraryService.getCopywritingFull(content.content_id)
      : contentLibraryService.getShootScriptFull(content.content_id)
    fetchFull
      .then((data) => {
        if (cancelled) return
        if (data.success) {
          setFullContent(data.data)
        } else {
          setFullError(data.message || '加载全文失败')
        }
      })
      .catch((err) => {
        if (cancelled) return
        console.error('加载全文失败:', err)
        setFullError('加载全文失败，请稍后重试')
      })
      .finally(() => {
        if (!cancelled) setFullLoading(false)
      })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [content?.id])

  if (!content) return null

  const formatDate = (dateString) => {
    return new Date(dateString).toLocaleString('zh-CN')
  }

  const getTypeName = (type) => {
    const typeMap = {
      'script': '拍摄脚本',
      'shoot_script': '拍摄脚本',
      'copywriting': '口播文案',
      'video': '视频',
      'audio': '音频'
    }
    return typeMap[type] || type
  }

  const handleCopy = async (text) => {
    try {
      await navigator.clipboard.writeText(text)
      if (onCopy) onCopy(true)
    } catch (err) {
      console.error('复制失败:', err)
      if (onCopy) onCopy(false)
    }
  }

  // 「在编辑器中打开」：写 sessionStorage + 派发跨页跳转事件，目标页 mount 时加载全文
  const handleOpenInEditor = () => {
    const tab = isCopywriting ? ROUTE_PATHS.COPYWRITING : ROUTE_PATHS.SHOOT_SCRIPT
    const storageKey = isCopywriting ? 'copywriting:pending_content' : 'shoot_script:pending_content'
    sessionStorage.setItem(storageKey, content.content_id)
    window.dispatchEvent(new CustomEvent('tab-change-with-data', {
      detail: { tab, contentId: content.content_id, contentType: content.content_type }
    }))
    onClose()
  }

  return (
    <AnimatePresence>
      <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
        <motion.div
          initial={{ opacity: 0, scale: 0.95 }}
          animate={{ opacity: 1, scale: 1 }}
          exit={{ opacity: 0, scale: 0.95 }}
          className="bg-white rounded-xl shadow-2xl w-full max-w-4xl max-h-[90vh] overflow-hidden"
        >
          {/* 标题栏 */}
          <div className="flex items-center justify-between p-6 border-b border-gray-100">
            <div>
              <h2 className="text-xl font-bold text-gray-800">{content.title || '未命名内容'}</h2>
              <div className="flex items-center gap-2 mt-1">
                <span className="px-2 py-0.5 bg-purple-100 text-purple-700 rounded text-xs font-medium">
                  {getTypeName(content.content_type)}
                </span>
                <div className="flex items-center gap-1 text-xs text-gray-500">
                  <span>📅</span>
                  <span>{formatDate(content.created_at)}</span>
                </div>
              </div>
            </div>
            <button
              onClick={onClose}
              className="p-2 hover:bg-gray-100 rounded-lg transition-colors text-xl"
            >
              ✕
            </button>
          </div>

          {/* 内容区域 */}
          <div className="p-6 overflow-y-auto max-h-[60vh]">
            {/* 摘要 */}
            {content.summary && (
              <div className="mb-6">
                <h3 className="text-sm font-medium text-gray-700 mb-2">摘要</h3>
                <p className="text-gray-600">{content.summary}</p>
              </div>
            )}

            {/* 话题标签 */}
            {content.topics && content.topics.length > 0 && (
              <div className="mb-6">
                <h3 className="text-sm font-medium text-gray-700 mb-2 flex items-center gap-1">
                  🏷️ 关联话题
                </h3>
                <div className="flex flex-wrap gap-2">
                  {content.topics.map((topic, idx) => (
                    <span
                      key={idx}
                      className="px-3 py-1 bg-blue-50 text-blue-700 rounded-full text-sm"
                    >
                      {topic.name || topic.topic}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* 内容标签 */}
            {content.tags && content.tags.length > 0 && (
              <div className="mb-6">
                <h3 className="text-sm font-medium text-gray-700 mb-2 flex items-center gap-1">
                  🏷️ 标签
                </h3>
                <div className="flex flex-wrap gap-2">
                  {content.tags.map((tag, idx) => (
                    <span
                      key={idx}
                      className="px-3 py-1 bg-gray-100 text-gray-700 rounded-full text-sm"
                    >
                      {tag}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* 正文内容 */}
            <div className="mb-6">
              <div className="flex items-center justify-between mb-2">
                <h3 className="text-sm font-medium text-gray-700 flex items-center gap-1">
                  📄 内容正文
                </h3>
                {!supportsFullContent && (
                  <button
                    onClick={() => setShowFullContent(!showFullContent)}
                    className="text-sm text-purple-600 hover:text-purple-700 transition-colors"
                  >
                    {showFullContent ? '收起' : '展开全部'}
                  </button>
                )}
              </div>

              {supportsFullContent ? (
                <div>
                  {fullLoading && (
                    <div className="p-4 bg-gray-50 rounded-lg text-sm text-gray-500">
                      全文加载中…
                    </div>
                  )}
                  {fullError && (
                    <div className="p-4 bg-red-50 rounded-lg text-sm text-red-600">
                      {fullError}
                    </div>
                  )}
                  {fullContent && isCopywriting && (
                    <div>
                      {fullContent.hooks && fullContent.hooks.length > 0 && (
                        <div className="mb-4">
                          <h4 className="text-xs font-medium text-gray-500 mb-2">钩子</h4>
                          <div className="space-y-2">
                            {fullContent.hooks.map((hook, idx) => (
                              <div key={idx} className="p-3 bg-gray-50 rounded-lg text-sm text-gray-700">
                                {idx + 1}. {hook}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                      <div className="p-4 bg-gray-50 rounded-lg">
                        <pre className="whitespace-pre-wrap text-gray-700 text-sm font-sans">
                          {fullContent.content || '暂无内容'}
                        </pre>
                      </div>
                      <button
                        onClick={() => handleCopy(fullContent.content || '')}
                        className="mt-2 flex items-center gap-1 text-sm text-gray-600 hover:text-purple-600 transition-colors"
                      >
                        📋 复制内容
                      </button>
                    </div>
                  )}
                  {fullContent && isShootScript && (
                    <div>
                      {fullContent.hooks && fullContent.hooks.length > 0 && (
                        <div className="mb-4">
                          <h4 className="text-xs font-medium text-gray-500 mb-2">钩子</h4>
                          <div className="space-y-2">
                            {fullContent.hooks.map((hook, idx) => (
                              <div key={idx} className="p-3 bg-gray-50 rounded-lg text-sm text-gray-700">
                                {idx + 1}. {hook}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                      {fullContent.call_to_action && (
                        <div className="mb-4 p-3 bg-blue-50 rounded-lg text-sm text-gray-700">
                          行动号召：{fullContent.call_to_action}
                        </div>
                      )}
                      <div className="space-y-3">
                        {(fullContent.shots || []).map((shot) => (
                          <div key={shot.shot_number} className="p-3 bg-gray-50 rounded-lg">
                            <div className="flex items-center gap-2 mb-2">
                              <span className="px-2 py-0.5 bg-purple-600 text-white rounded text-xs font-medium">
                                镜头{shot.shot_number}
                              </span>
                              <span className="text-xs text-gray-500">{shot.duration}</span>
                            </div>
                            <p className="text-sm text-gray-700 mb-1">
                              <span className="text-gray-500">画面：</span>{shot.visual_description}
                            </p>
                            <p className="text-sm text-gray-700">
                              <span className="text-gray-500">台词：</span>{shot.dialogue}
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <div>
                  <div className={`p-4 bg-gray-50 rounded-lg ${showFullContent ? '' : 'line-clamp-10'}`}>
                    <pre className="whitespace-pre-wrap text-gray-700 text-sm font-sans">
                      {content.content || '暂无内容'}
                    </pre>
                  </div>
                  <button
                    onClick={() => handleCopy(content.content || '')}
                    className="mt-2 flex items-center gap-1 text-sm text-gray-600 hover:text-purple-600 transition-colors"
                  >
                    📋 复制内容
                  </button>
                </div>
              )}
            </div>

            {/* 关联内容 */}
            {relatedContents && relatedContents.length > 0 && (
              <div>
                <h3 className="text-sm font-medium text-gray-700 mb-3">关联内容</h3>
                <div className="space-y-2">
                  {relatedContents.map((item) => (
                    <div
                      key={item.id}
                      className="p-3 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors cursor-pointer"
                    >
                      <div className="flex items-start justify-between">
                        <div className="flex-1">
                          <p className="text-sm font-medium text-gray-800 mb-1">
                            {item.title || '未命名内容'}
                          </p>
                          <p className="text-xs text-gray-500 line-clamp-2">
                            {item.summary || item.content?.substring(0, 100)}
                          </p>
                        </div>
                        <span className="ml-2 text-xs text-gray-400">
                          {new Date(item.created_at).toLocaleDateString('zh-CN')}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* 底部操作栏 */}
          <div className="flex justify-end gap-3 p-6 border-t border-gray-100 bg-gray-50">
            <button
              onClick={onClose}
              className="px-6 py-2 text-gray-600 hover:bg-gray-200 rounded-lg transition-colors"
            >
              关闭
            </button>
            {supportsFullContent && (
              <button
                onClick={handleOpenInEditor}
                className="flex items-center gap-2 px-6 py-2 border border-purple-600 text-purple-600 rounded-lg hover:bg-purple-50 transition-colors"
              >
                ✏️ 在编辑器中打开
              </button>
            )}
            <button
              onClick={() => handleCopy(fullContent?.content || content.content || '')}
              className="flex items-center gap-2 px-6 py-2 bg-purple-600 text-white rounded-lg hover:bg-purple-700 transition-colors"
            >
              📋 复制内容
            </button>
          </div>
        </motion.div>
      </div>
    </AnimatePresence>
  )
}

export default ContentDetailModal