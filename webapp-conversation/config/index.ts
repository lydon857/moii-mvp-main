import type { AppInfo } from '@/types/app'
export const APP_ID = `${process.env.NEXT_PUBLIC_APP_ID}`
export const API_URL = `${process.env.NEXT_PUBLIC_API_URL}`
// API_KEY 仅服务端使用，不带 NEXT_PUBLIC_ 前缀，避免泄漏到客户端
export const API_KEY = `${process.env.APP_KEY ?? ''}`
export const APP_INFO: AppInfo = {
  title: 'MOII 智能助手',
  description: 'MOII 电竞馆智能助手 — 查余额·报障·点餐·游戏推荐',
  copyright: '© 2026 MOII',
  privacy_policy: '',
  default_language: 'zh-Hans',
  disable_session_same_site: false,
}

export const isShowPrompt = false
export const promptTemplate = 'I want you to act as a javascript console.'

export const API_PREFIX = '/api'

// 画像学习服务地址（关窗/离开页面时触发）
// 默认空字符串 = 同源路径,由 nginx 反代 /api/learn/* 到 mock-api-memory
// 本地开发可设 NEXT_PUBLIC_LEARN_API_URL=http://localhost:8004
export const LEARN_API_URL = `${process.env.NEXT_PUBLIC_LEARN_API_URL || ''}`

export const LOCALE_COOKIE_NAME = 'locale'

export const DEFAULT_VALUE_MAX_LEN = 48
