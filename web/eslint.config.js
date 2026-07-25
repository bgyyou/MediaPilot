import js from '@eslint/js'
import globals from 'globals'
import react from 'eslint-plugin-react'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import { defineConfig, globalIgnores } from 'eslint/config'

export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{js,jsx}'],
    extends: [
      js.configs.recommended,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
    ],
    plugins: { react },
    settings: { react: { version: 'detect' } },
    languageOptions: {
      ecmaVersion: 2020,
      globals: {
        ...globals.browser,
        ...globals.node,
      },
      parserOptions: {
        ecmaVersion: 'latest',
        ecmaFeatures: { jsx: true },
        sourceType: 'module',
      },
    },
    rules: {
      // 只取这两条：让 JSX 里的标识符（如 motion.div 的 motion）标记为已使用，
      // 不引入 react 插件全套规则避免误报洪水
      'react/jsx-uses-react': 'error',
      'react/jsx-uses-vars': 'error',
      'no-unused-vars': ['error', { varsIgnorePattern: '^[A-Z_]', argsIgnorePattern: '^_', caughtErrorsIgnorePattern: '^_' }],
      // SSE 解析等场景的空 catch 是有意为之（忽略不可解析的行）
      'no-empty': ['error', { allowEmptyCatch: true }],
      // contexts/routes 合法地混合导出组件与 hooks/常量
      'react-refresh/only-export-components': 'off',
      // 既有的 fetch-then-setState effect 模式在本项目大量使用，规则过于严格
      'react-hooks/set-state-in-effect': 'off',
      // 渲染期调用 Date.now() 等（缓存年龄显示），项目未启用 React Compiler
      'react-hooks/purity': 'off',
    },
  },
])
