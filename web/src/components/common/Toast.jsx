/**
 * Toast 通知组件
 *
 * fixed 定位右上角，3s 自动消失，success/error 两态
 * 通过 utils/toast.js 的 toast.success()/toast.error() 触发
 */
import { useEffect, useState } from 'react'
import { subscribeToast } from '../../utils/toast'

const AUTO_DISMISS_MS = 3000

export default function Toast() {
  const [items, setItems] = useState([])

  useEffect(() => {
    const remove = (id) => setItems((prev) => prev.filter((t) => t.id !== id))
    return subscribeToast((item) => {
      setItems((prev) => [...prev, item])
      setTimeout(() => remove(item.id), AUTO_DISMISS_MS)
    })
  }, [])

  if (items.length === 0) return null

  return (
    <div
      style={{
        position: 'fixed',
        top: '80px',
        right: '24px',
        zIndex: 9999,
        display: 'flex',
        flexDirection: 'column',
        gap: '8px',
        pointerEvents: 'none',
      }}
    >
      {items.map((item) => (
        <div
          key={item.id}
          role="status"
          style={{
            padding: '10px 16px',
            borderRadius: '8px',
            fontSize: '14px',
            color: 'var(--text-primary)',
            background: 'var(--bg-secondary, #1a1a1a)',
            border: `1px solid ${item.type === 'success' ? 'var(--success, #4ade80)' : 'var(--error, #f87171)'}`,
            boxShadow: '0 4px 12px rgba(0, 0, 0, 0.4)',
            maxWidth: '320px',
          }}
        >
          {item.type === 'success' ? '✓ ' : '✕ '}
          {item.message}
        </div>
      ))}
    </div>
  )
}
