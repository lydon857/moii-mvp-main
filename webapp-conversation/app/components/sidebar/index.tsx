import React from 'react'
import type { FC } from 'react'
import { useTranslation } from 'react-i18next'
import {
  ChatBubbleOvalLeftEllipsisIcon,
  PencilSquareIcon,
} from '@heroicons/react/24/outline'
import { ChatBubbleOvalLeftEllipsisIcon as ChatBubbleOvalLeftEllipsisSolidIcon } from '@heroicons/react/24/solid'
import type { ConversationItem } from '@/types/app'

function classNames(...classes: any[]) {
  return classes.filter(Boolean).join(' ')
}

const MAX_CONVERSATION_LENTH = 20

export interface ISidebarProps {
  copyRight: string
  currentId: string
  onCurrentIdChange: (id: string) => void
  list: ConversationItem[]
}

const Sidebar: FC<ISidebarProps> = ({
  copyRight,
  currentId,
  onCurrentIdChange,
  list,
}) => {
  const { t } = useTranslation()
  return (
    <div
      className="shrink-0 flex flex-col overflow-y-auto pc:w-[244px] tablet:w-[192px] mobile:w-[240px] tablet:h-[calc(100vh_-_3.5rem)] mobile:h-screen"
      style={{ background: '#0a0a0a', borderRight: '1px solid #2a2a1a' }}
    >
      {list.length < MAX_CONVERSATION_LENTH && (
        <div className="flex flex-shrink-0 p-4 !pb-0">
          <button
            onClick={() => { onCurrentIdChange('-1') }}
            className="w-full flex items-center h-9 px-3 text-sm rounded-lg transition-colors"
            style={{
              background: 'linear-gradient(135deg, rgba(245,158,11,0.1) 0%, rgba(245,158,11,0.05) 100%)',
              color: '#f59e0b',
              border: '1px solid rgba(245,158,11,0.2)',
            }}
            onMouseEnter={e => (e.currentTarget.style.borderColor = 'rgba(245,158,11,0.5)')}
            onMouseLeave={e => (e.currentTarget.style.borderColor = 'rgba(245,158,11,0.2)')}
          >
            <PencilSquareIcon className="mr-2 h-4 w-4" /> {t('app.chat.newChat')}
          </button>
        </div>
      )}

      <nav className="mt-4 flex-1 space-y-1 p-4 !pt-0">
        {list.map((item) => {
          const isCurrent = item.id === currentId
          const ItemIcon = isCurrent ? ChatBubbleOvalLeftEllipsisSolidIcon : ChatBubbleOvalLeftEllipsisIcon
          return (
            <div
              onClick={() => onCurrentIdChange(item.id)}
              key={item.id}
              className="group flex items-center rounded-lg px-2 py-2 text-sm font-medium cursor-pointer transition-colors"
              style={{
                background: isCurrent ? 'rgba(245,158,11,0.1)' : 'transparent',
                color: isCurrent ? '#f59e0b' : '#a0a0a0',
              }}
              onMouseEnter={e => { if (!isCurrent) e.currentTarget.style.background = '#1a1a1a' }}
              onMouseLeave={e => { if (!isCurrent) e.currentTarget.style.background = 'transparent' }}
            >
              <ItemIcon
                className="mr-3 h-5 w-5 flex-shrink-0"
                style={{ color: isCurrent ? '#f59e0b' : '#666' }}
                aria-hidden="true"
              />
              <span className="truncate">{item.name}</span>
            </div>
          )
        })}
      </nav>
      <div className="flex flex-shrink-0 pr-4 pb-4 pl-4">
        <div className="font-normal text-xs" style={{ color: '#444' }}>
          {copyRight} {(new Date()).getFullYear()}
        </div>
      </div>
    </div>
  )
}

export default React.memo(Sidebar)
