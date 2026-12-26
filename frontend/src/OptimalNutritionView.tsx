import { useEffect, useRef } from 'react'

type BeforeInstallPromptEvent = Event & {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

export function OptimalNutritionView() {
  const frameRef = useRef<HTMLIFrameElement>(null)
  const deferredPromptRef = useRef<BeforeInstallPromptEvent | null>(null)

  useEffect(() => {
    function handleBeforeInstallPrompt(event: Event) {
      event.preventDefault()
      deferredPromptRef.current = event as BeforeInstallPromptEvent
    }
    function handleAppInstalled() {
      deferredPromptRef.current = null
      frameRef.current?.contentWindow?.postMessage(
        { type: 'nutrition-install-result', installed: true },
        window.location.origin,
      )
    }
    window.addEventListener('beforeinstallprompt', handleBeforeInstallPrompt)
    window.addEventListener('appinstalled', handleAppInstalled)
    return () => {
      window.removeEventListener('beforeinstallprompt', handleBeforeInstallPrompt)
      window.removeEventListener('appinstalled', handleAppInstalled)
    }
  }, [])

  useEffect(() => {
    function handleMessage(event: MessageEvent) {
      if (event.origin !== window.location.origin) return
      const frameWindow = frameRef.current?.contentWindow
      if (event.source !== frameWindow) return

      if (event.data?.type === 'nutrition-install-app') {
        const promptEvent = deferredPromptRef.current
        if (promptEvent) {
          deferredPromptRef.current = null
          void promptEvent.prompt().then(async () => {
            const choice = await promptEvent.userChoice
            frameWindow?.postMessage(
              { type: 'nutrition-install-result', installed: choice.outcome === 'accepted' },
              window.location.origin,
            )
          })
        } else {
          frameWindow?.postMessage(
            { type: 'nutrition-install-guide' },
            window.location.origin,
          )
        }
      }
    }
    window.addEventListener('message', handleMessage)
    return () => window.removeEventListener('message', handleMessage)
  }, [])

  return (
    <iframe
      ref={frameRef}
      className="optimal-frame"
      title="Optimal Nutrition"
      src="./optimal-nutrition/index.html"
    />
  )
}
