import { useEffect, useRef } from 'react'
import { UI_SWITCH_MESSAGE_TYPE, type UiMode } from './uiMode'

type Props = {
  onSwitchMode: (mode: UiMode) => void
}

export function OptimalNutritionView({ onSwitchMode }: Props) {
  const frameRef = useRef<HTMLIFrameElement>(null)

  useEffect(() => {
    function handleMessage(event: MessageEvent) {
      if (event.origin !== window.location.origin) return
      if (event.source !== frameRef.current?.contentWindow) return
      if (event.data?.type === UI_SWITCH_MESSAGE_TYPE && event.data?.mode === 'rag') {
        onSwitchMode('rag')
      }
    }
    window.addEventListener('message', handleMessage)
    return () => window.removeEventListener('message', handleMessage)
  }, [onSwitchMode])

  return (
    <iframe
      ref={frameRef}
      className="optimal-frame"
      title="Optimal Nutrition"
      src="./optimal-nutrition/index.html"
    />
  )
}
