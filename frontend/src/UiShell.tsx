import { useCallback, useState } from 'react'
import { OptimalNutritionView } from './OptimalNutritionView.tsx'
import { persistUiMode, readUiMode, type UiMode } from './uiMode.ts'
import App from './App.tsx'

export function UiShell() {
  const [mode, setMode] = useState<UiMode>(() => readUiMode())
  const switchMode = useCallback((next: UiMode) => {
    setMode(next)
    persistUiMode(next)
    window.scrollTo(0, 0)
  }, [])

  return mode === 'optimal' ? (
    <OptimalNutritionView onSwitchMode={switchMode} />
  ) : (
    <App onSwitchToOptimal={() => switchMode('optimal')} />
  )
}
