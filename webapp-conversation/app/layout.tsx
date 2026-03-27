import type { Metadata } from 'next'
import { getLocaleOnServer } from '@/i18n/server'

import './styles/globals.css'
import './styles/markdown.scss'

export const metadata: Metadata = {
  title: '8PClaw 智能助手',
  description: '8PClaw 电竞馆智能助手 — 查余额·报障·点餐·游戏推荐',
  icons: { icon: '/favicon.ico' },
}

const LocaleLayout = async ({
  children,
}: {
  children: React.ReactNode
}) => {
  const locale = await getLocaleOnServer()
  return (
    <html lang={locale ?? 'zh-Hans'} className="h-full">
      <body className="h-full overflow-hidden" style={{ background: '#0a0a0a' }}>
        {children}
      </body>
    </html>
  )
}

export default LocaleLayout
