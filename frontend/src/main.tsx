import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/index.css'
import App from './App'
import { applyMotion } from './utils/motion'

applyMotion()      // before the first render, so nothing starts to move against the visitor's choice
// Scroll-reveal starting states apply only where they can be undone (IntersectionObserver present). base.css also asks for motion to be on.
if (typeof IntersectionObserver !== 'undefined') document.documentElement.classList.add('reveal-ready')

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
