import { useEffect, useState } from 'react'
import './App.css'

type MessageResponse = {
  message: string
}

type LoadState =
  | { status: 'loading' }
  | { status: 'ready'; message: string }
  | { status: 'error'; message: string }

const CONNECTION_ERROR =
  'Could not connect to the API. Check that the server is running on port 8000.'

function App() {
  const [state, setState] = useState<LoadState>({ status: 'loading' })

  useEffect(() => {
    const controller = new AbortController()

    async function loadMessage() {
      try {
        const response = await fetch('/api/message', {
          signal: controller.signal,
        })
        if (!response.ok) {
          throw new Error(`The API returned status ${response.status}.`)
        }
        const data = (await response.json()) as MessageResponse
        if (typeof data.message !== 'string' || data.message.length === 0) {
          throw new Error('The API response did not include a message.')
        }
        setState({ status: 'ready', message: data.message })
      } catch (error) {
        if (error instanceof DOMException && error.name === 'AbortError') {
          return
        }
        const message =
          error instanceof TypeError
            ? CONNECTION_ERROR
            : error instanceof Error
              ? error.message
              : CONNECTION_ERROR
        setState({ status: 'error', message })
      }
    }

    void loadMessage()
    return () => controller.abort()
  }, [])

  return (
    <main id="center">
      <h1>Nutrition Research Assistant</h1>
      {state.status === 'loading' && <p role="status">Loading message…</p>}
      {state.status === 'ready' && <p role="status">{state.message}</p>}
      {state.status === 'error' && (
        <p role="alert" className="error">
          {state.message}
        </p>
      )}
    </main>
  )
}

export default App
