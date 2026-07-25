/**
 * Analytics API - 用户真实活动看板
 * 对接后端 GET /api/v1/analytics/dashboard（需登录）
 */
import { request } from './api'

/**
 * 拉取用户创作看板数据
 * @param {number} days 窗口天数（7-90）
 * 返回 { window_days, overview, daily_content, content_type_split, top_hot_topics }
 */
export async function fetchDashboard(days = 30) {
  const res = await request(`/api/v1/analytics/dashboard?days=${days}`)
  return res?.data || null
}
