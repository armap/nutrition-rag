import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { ChatWidget, type WidgetLang } from './ChatWidget.tsx'
import { OptimalNutritionView } from './OptimalNutritionView.tsx'

function readWidgetLang(): WidgetLang {
  const lang = new URLSearchParams(window.location.search).get('lang')
  return lang === 'es' || lang === 'en' ? lang : 'ca'
}

const isWidget = new URLSearchParams(window.location.search).get('widget') === '1'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {isWidget ? <ChatWidget initialLang={readWidgetLang()} /> : <OptimalNutritionView />}
  </StrictMode>,
)
