# TimeFlow — Timesheet Management (Frontend)

React 19 + Vite + Tailwind CSS v4, wired to the TimeFlow FastAPI backend
(see `../backend`). No mock data — every page reads and writes through the
real API.

## Run it

1. Start the backend first (see `../backend/README.md`) — it needs to be
   reachable at the URL in `.env` below.
2. Then:

```bash
npm install
npm run dev      # http://localhost:5173
```

```bash
npm run build     # production build to dist/
npm run preview   # serve the production build locally
```

## Configuration

`.env` (already included, pointing at a local backend):

```
VITE_API_URL=http://localhost:8000/api/v1
```

Change this if the backend runs somewhere else. The backend's `CORS_ORIGINS`
must include whatever origin this frontend is served from.

## Demo logins

Password for every seeded account is `Password123!` (see
`../database/mysql/README.md` for the full list):

| Email | Role |
|---|---|
| sarah.wilson@company.com | manager |
| mark.johnson@company.com | manager |
| john.smith@company.com | employee |
| jane.doe@company.com | employee |

Google/Microsoft sign-in buttons are placeholders — the backend has the
OAuth exchange flow implemented but needs real client credentials in its
`.env` to work end-to-end.

## API wiring

- **`src/lib/api.ts`** — the only place that talks to the backend. A thin
  `fetch` wrapper handles JWT storage (`localStorage`), attaches the bearer
  token to every request, and silently refreshes an expired access token
  once before retrying a failed request. Typed request helpers are grouped
  by resource: `authApi`, `usersApi`, `projectsApi`, `timesheetsApi`,
  `reportsApi`, `notificationsApi`.
- **`src/lib/dates.ts` / `src/lib/format.ts`** — small helpers for the
  Monday–Sunday week math and status-label formatting the UI needs (the API
  returns lowercase statuses like `"submitted"`; the UI shows "Pending").
- Every page component fetches its own data in a `useEffect` and renders a
  loading/error state — there's no global client-side cache or state
  library, since the page set is small enough not to need one.
- IDs are real UUID strings end-to-end (no numeric mock IDs).

## What changed in this pass

- **Redesigned visual identity.** A dark ink sidebar with a muted brass
  accent, flat hairline-bordered panels instead of drop shadows, and IBM
  Plex Mono with tabular figures for every number that represents logged
  time (hour cells, totals, dates), so columns of hours line up like a real
  ledger. IBM Plex Sans handles all UI text and navigation.
- **One centralized theme file.** Every color, font, and radius used anywhere
  in the app is defined once, in `src/index.css`, and consumed through
  Tailwind utility classes (`bg-primary`, `text-ink-soft`, `border-line`,
  `bg-brass`, `bg-success-bg`, …) — never a hardcoded hex value in a
  component. Re-theme the whole product by editing the token values at the
  top of `src/index.css`.
- **Shared UI primitives** (`src/lib/ui.tsx`): `StatusBadge`, `Avatar`,
  `SearchInput`, `FilterTabs`, `Panel`, and the icon set, so every page uses
  the same building blocks instead of re-implementing badges/cards per file.

## Theme system

`src/index.css` is the single source of truth. It defines raw token values
under `:root` (e.g. `--primary: #23345A;`) and maps them to Tailwind color
names under `@theme inline` (e.g. `--color-primary: var(--primary);`), which
is what makes `bg-primary`, `text-primary`, etc. available as utility
classes throughout the app. To change the whole app's palette or fonts,
edit only the values under `:root` — no component files need to change.

## Known gaps

- Preferences (week-start day, time format, notification toggles) on the
  Settings page are UI-only — there's no backend endpoint for user
  preferences yet, so they don't persist across devices.
- Project creation from the Projects page uses `POST /projects`, but there's
  no member-management UI yet (the API supports adding/removing members;
  it's just not wired to a control).
