/**
 * 热点搜索服务
 */
import { request, downloadFile } from './api'

export const trendingService = {
  async search(keyword, options = {}) {
    return request('/api/v1/trending/search', {
      method: 'POST',
      body: JSON.stringify({
        keyword,
        platforms: options.platforms || ['baidu', 'toutiao'],
        days: options.days || 7,
        force_refresh: options.forceRefresh || false,
      }),
    }).then(result => result.data)
  },

  async summarize(topic) {
    return request('/api/v1/trending/summary', {
      method: 'POST',
      body: JSON.stringify({
        title: topic.title,
        summary: topic.summary || '',
        url: topic.source_url || topic.url || '',
        source: topic.source,
      }),
    }).then(result => result.data)
  },

  async export(keyword, format = 'csv', options = {}) {
    const platforms = (options.platforms || ['baidu', 'toutiao']).join(',')
    const days = options.days || 7
    return downloadFile(
      `/api/v1/trending/export?keyword=${encodeURIComponent(keyword)}&format=${format}&platforms=${encodeURIComponent(platforms)}&days=${days}`,
      `hot-topics-${keyword}.${format}`
    )
  },

  async hotBoard() {
    return request('/api/v1/trending/hot-board').then(result => result.data)
  },
}
