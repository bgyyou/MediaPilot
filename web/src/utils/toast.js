/**
 * 轻量 toast 通知
 * 与 components/common/Toast.jsx 配合：toast 负责发事件，Toast 组件负责渲染
 */

const listeners = new Set()

function emit(type, message) {
  const item = { id: Date.now() + Math.random(), type, message }
  listeners.forEach((fn) => fn(item))
}

export function subscribeToast(fn) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

export const toast = {
  success(message) {
    emit('success', message)
  },
  error(message) {
    emit('error', message)
  },
}

export default toast
