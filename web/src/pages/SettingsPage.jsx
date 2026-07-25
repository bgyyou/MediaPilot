import { useEffect, useState } from 'react'
import {
  getLocalPreferences,
  fetchPreferences,
  updatePreferences,
  resetPreferences,
} from '../services/preferences'

const THEME_OPTIONS = [
  { value: 'dark', label: '深色（当前版本仅支持深色）' },
]

const LANGUAGE_OPTIONS = [
  { value: 'zh-CN', label: '简体中文' },
]

const PLATFORM_OPTIONS = [
  { value: 'douyin', label: '抖音' },
  { value: 'xiaohongshu', label: '小红书' },
  { value: 'bilibili', label: 'B站' },
]

const styles = {
  page: { padding: '24px', maxWidth: '768px', margin: '0 auto' },
  title: { fontSize: '24px', fontWeight: '700', color: 'var(--text-primary)', marginBottom: '24px' },
  sectionTitle: { fontSize: '16px', fontWeight: '600', color: 'var(--text-primary)', marginBottom: '16px' },
  stack: { display: 'flex', flexDirection: 'column', gap: '24px' },
  fieldStack: { display: 'flex', flexDirection: 'column', gap: '16px' },
  label: { display: 'block', fontSize: '13px', fontWeight: '500', color: 'var(--text-secondary)', marginBottom: '8px' },
  select: {
    width: '100%',
    padding: '10px 14px',
    fontSize: '14px',
    background: 'var(--bg-secondary)',
    color: 'var(--text-primary)',
    border: '1px solid var(--border-color)',
    borderRadius: '8px',
    outline: 'none',
  },
  hint: { fontSize: '12px', color: 'var(--text-tertiary)', marginTop: '6px' },
  about: { fontSize: '13px', color: 'var(--text-secondary)', lineHeight: '1.8' },
}

function SettingsPage() {
  const [prefs, setPrefs] = useState(getLocalPreferences())
  const [loading, setLoading] = useState(false)
  const [status, setStatus] = useState({ kind: '', text: '' })

  useEffect(() => {
    fetchPreferences()
      .then(setPrefs)
      .catch((e) => {
        console.warn('拉取偏好失败，使用本地缓存', e)
      })
  }, [])

  const apply = async (patch) => {
    setLoading(true)
    try {
      const next = await updatePreferences(patch)
      setPrefs(next)
      setStatus({ kind: 'ok', text: '已保存' })
    } catch (e) {
      setStatus({ kind: 'err', text: e?.message || '保存失败' })
    } finally {
      setLoading(false)
      setTimeout(() => setStatus({ kind: '', text: '' }), 1500)
    }
  }

  const handleReset = async () => {
    if (!confirm('确定重置所有偏好为默认值？')) return
    setLoading(true)
    try {
      const next = await resetPreferences()
      setPrefs(next)
      setStatus({ kind: 'ok', text: '已重置为默认' })
    } catch (e) {
      setStatus({ kind: 'err', text: e?.message || '重置失败' })
    } finally {
      setLoading(false)
      setTimeout(() => setStatus({ kind: '', text: '' }), 1500)
    }
  }

  return (
    <div style={styles.page}>
      <h2 style={styles.title}>设置</h2>

      <div style={styles.stack}>
        <div className="card">
          <h3 style={styles.sectionTitle}>外观与语言</h3>

          <div style={styles.fieldStack}>
            <Field label="主题">
              <Select
                value="dark"
                options={THEME_OPTIONS}
                disabled
                onChange={() => {}}
              />
              <p style={styles.hint}>浅色主题暂未开放，当前版本仅支持深色。</p>
            </Field>

            <Field label="语言">
              <Select
                value="zh-CN"
                options={LANGUAGE_OPTIONS}
                disabled
                onChange={() => {}}
              />
              <p style={styles.hint}>多语言暂未开放，当前版本仅支持简体中文。</p>
            </Field>
          </div>
        </div>

        <div className="card">
          <h3 style={styles.sectionTitle}>通知与编辑</h3>

          <div style={styles.fieldStack}>
            <Toggle
              label="开启推送通知"
              checked={prefs.notifications}
              disabled={loading}
              onChange={(v) => apply({ notifications: v })}
            />

            <Toggle
              label="编辑器自动保存"
              checked={prefs.auto_save}
              disabled={loading}
              onChange={(v) => apply({ auto_save: v })}
            />
          </div>
        </div>

        <div className="card">
          <h3 style={styles.sectionTitle}>创作默认</h3>
          <Field label="默认平台">
            <Select
              value={prefs.default_platform}
              options={PLATFORM_OPTIONS}
              disabled={loading}
              onChange={(v) => apply({ default_platform: v })}
            />
          </Field>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <button
            type="button"
            onClick={handleReset}
            disabled={loading}
            className="btn btn-secondary"
          >
            重置为默认
          </button>
          {status.text && (
            <span
              style={{
                fontSize: '13px',
                color: status.kind === 'ok' ? 'var(--success)' : 'var(--error)',
              }}
            >
              {status.text}
            </span>
          )}
        </div>

        <div className="card">
          <h3 style={styles.sectionTitle}>关于</h3>
          <div style={styles.about}>
            <p>MediaPilot v3 — 新媒体一站式提效工具</p>
            <p>偏好设置跨设备同步，登录后自动加载。</p>
          </div>
        </div>
      </div>
    </div>
  )
}

function Field({ label, children }) {
  return (
    <div>
      <label style={styles.label}>{label}</label>
      {children}
    </div>
  )
}

function Select({ value, options, onChange, disabled }) {
  return (
    <select
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value)}
      style={{ ...styles.select, opacity: disabled ? 0.6 : 1 }}
    >
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  )
}

function Toggle({ label, checked, onChange, disabled }) {
  return (
    <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', cursor: 'pointer' }}>
      <span style={{ fontSize: '14px', color: 'var(--text-primary)' }}>{label}</span>
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        style={{ width: '18px', height: '18px', accentColor: 'var(--primary)' }}
      />
    </label>
  )
}

export default SettingsPage
