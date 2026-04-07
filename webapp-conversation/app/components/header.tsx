import type { FC } from 'react'
import React from 'react'
import {
  Bars3Icon,
  PencilSquareIcon,
} from '@heroicons/react/24/solid'

export interface IHeaderProps {
  title: string
  isMobile?: boolean
  onShowSideBar?: () => void
  onCreateNewChat?: () => void
}

const Header: FC<IHeaderProps> = ({
  title,
  isMobile,
  onShowSideBar,
  onCreateNewChat,
}) => {
  return (
    <div className="shrink-0 flex items-center justify-between h-14 px-4"
      style={{
        background: 'linear-gradient(135deg, #0a0a0a 0%, #1a1a0a 50%, #0a0a0a 100%)',
        borderBottom: '1px solid #2a2a1a',
      }}>
      {isMobile
        ? (
          <div
            className='flex items-center justify-center h-8 w-8 cursor-pointer'
            onClick={() => onShowSideBar?.()}
          >
            <Bars3Icon className="h-4 w-4" style={{ color: '#a0a0a0' }} />
          </div>
        )
        : <div></div>}
      <div className='flex items-center space-x-3'>
        <span style={{ fontSize: '26px' }}>🎮</span>
        <div>
          <div className="text-sm font-bold" style={{
            background: 'linear-gradient(90deg, #f59e0b, #fbbf24)',
            WebkitBackgroundClip: 'text',
            WebkitTextFillColor: 'transparent',
          }}>MOII</div>
          <div className="text-xs" style={{ color: '#666' }}>墨一 · 电竞馆智能助手</div>
        </div>
      </div>
      {isMobile
        ? (
          <div className='flex items-center justify-center h-8 w-8 cursor-pointer' onClick={() => onCreateNewChat?.()}>
            <PencilSquareIcon className="h-4 w-4" style={{ color: '#a0a0a0' }} />
          </div>)
        : (
          <div className='flex items-center space-x-1'>
            <span className="inline-block w-2 h-2 rounded-full" style={{ background: '#22c55e' }}></span>
            <span className="text-xs" style={{ color: '#22c55e' }}>在线</span>
          </div>
        )}
    </div>
  )
}

export default React.memo(Header)
