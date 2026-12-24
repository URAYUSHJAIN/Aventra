# Aventra frontend

React 19, TypeScript, Vite 8 and Tailwind v4. It shows what the Flask API returns and invents nothing: missing data has its own visible state.

## Commands (Node.js 22.13 or newer)

- `npm ci`: install the locked packages
- `npm run dev`: development server; `/api` goes to `http://127.0.0.1:5000` (set `AVENTRA_API_PROXY` for another address)
- `npm test` and `npm run typecheck`: Vitest with jsdom, then the type check (the build does not check types)
- `npm run build`: production files in `dist/`

In Windows PowerShell use `npm.cmd` if scripts are blocked.

## Data flow

`services/*.ts` (all network calls, typed by `types/api.ts`) → `hooks/useApiResource.ts` (loading, success, error) → `pages/` and `components/`.

## Folders in `src/`

- `App.tsx`: routes, page titles, one lazy chunk per page
- `components/common`: shared parts; wrap a panel in `ErrorBoundary` so an error stays inside it
- `components/intelligence`, `components/adaptive`: analysis panels; `StateViews.tsx` has the loading, error and unavailable states
- `components/search`: instrument search; `components/visual`: decorative 3D, loaded near the viewport
- `styles`: `tokens.css` first (colours, sizes), then one file per area; fonts are in `public/fonts`
- `test`: fetch mock and fixtures; tests never call a real server

Optional build settings are in `.env.example`. Everything that starts with `VITE_` is public: never put a secret there.
