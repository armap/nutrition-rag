export type UiMode = 'optimal' | 'rag'

export const UI_MODE_STORAGE_KEY = 'nutrition_rag_ui_mode'
export const UI_SWITCH_MESSAGE_TYPE = 'nutrition-ui-switch'

export function readUiMode(search: string = window.location.search): UiMode {
  const param = new URLSearchParams(search).get('ui')
  if (param === 'rag' || param === 'optimal') return param
  try {
    const stored = window.localStorage.getItem(UI_MODE_STORAGE_KEY)
    if (stored === 'rag' || stored === 'optimal') return stored
  } catch {
    // Ignore storage failures.
  }
  return 'optimal'
}

export function persistUiMode(mode: UiMode): void {
  try {
    window.localStorage.setItem(UI_MODE_STORAGE_KEY, mode)
  } catch {
    // Ignore storage failures.
  }
  const url = new URL(window.location.href)
  url.searchParams.set('ui', mode)
  window.history.replaceState(null, '', `${url.pathname}${url.search}${url.hash}`)
}
