// Self-hosted fonts, Blueprint stylesheet, and reload trigger for static public, legal, and error pages.
import '@fontsource/ibm-plex-sans/latin-400.css'
import '@fontsource/ibm-plex-sans/latin-500.css'
import '@fontsource/ibm-plex-mono/latin-500.css'
import '@fontsource/chakra-petch/latin-600.css'
import './pages.css'

for (const btn of document.querySelectorAll<HTMLButtonElement>('button[data-reload]')) {
  btn.addEventListener('click', () => window.location.reload())
}
