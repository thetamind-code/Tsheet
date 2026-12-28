# Free trials — what to change (5 small edits)

New files (copy in as they are — same folders as in this zip):

    backend/app/models/trial.py
    backend/app/repositories/trial_repo.py      (its two tables are created automatically on first use)
    backend/app/services/trial_service.py
    backend/app/routers/trial_router.py
    frontend/src/lib/trialApi.ts
    frontend/src/components/TrialRequestsPage.tsx   (superuser page)
    frontend/src/components/TrialCta.tsx            (landing-page button + request form)

Needs `app/services/app_link.py` and the themed `email_template.py` from the earlier updates (the code falls back
gracefully if the template is missing). `ACTIVATION_CODE_SECRET` must be set to a real value in the backend `.env`
(the same one you already use with the code generator) — approving fails with a clear message if it isn't.

## 1. backend/app/main.py
```python
from app.routers import trial_router            # with the other router imports
...
app.include_router(trial_router.public_router, prefix=API_PREFIX)   # with the other include_router lines
app.include_router(trial_router.router, prefix=API_PREFIX)
```

## 2. frontend/src/App.tsx
```tsx
import TrialRequestsPage from "./components/TrialRequestsPage";

// in the Page union type:
  | "trial-requests"

// in lockedPageAllowed (so it also works before a licence is active), add:
  p === "trial-requests"

// at the top of renderPage(), right after the `gatedBy` block:
  if (page === "trial-requests") {
    return isSuperuser(currentUser) ? <TrialRequestsPage /> : <EmployeeDashboard user={currentUser} onOpenTimesheet={() => setPage("timesheets")} />;
  }
```

## 3. frontend/src/components/AppShell.tsx
```tsx
// in the SU object:
  trials: { id: "trial-requests", label: "Trial Requests", icon: UsersIcon },

// add SU.trials to every Product Management list, e.g.
const productManagement: NavGroup = { heading: "Product Management", items: [SU.organizations, SU.license, SU.activation, SU.trials, ...] };
groups.push({ heading: "Product Management", items: [SU.organizations, SU.activation, SU.trials, ...] });

// in the pageTitle map:
  "trial-requests": "Trial Requests",
```

## 4. frontend/src/components/HomePage.tsx (landing page)
```tsx
import TrialCta from "./TrialCta";
...
<TrialCta />                                   {/* next to your existing sign-in / get-started button */}
<TrialCta label="Try it free" variant="outline" />   {/* optional: another look / another place */}
```
It renders nothing while trials are switched off in Trial Requests → Trial settings.

## 5. Rebuild
`docker compose -f docker-compose.prod.yml up -d --build backend frontend` (or your usual deploy).

## How it works
1. Visitor fills "Start free trial" → a *pending* request (nothing is created). The visitor gets an acknowledgement email; every superuser gets a "new request" email.
2. Superuser opens Product Management → Trial Requests, picks the length (from the configured list, default 5 / 7 / 14 days), seats and plan, and approves.
3. In one transaction Tsheet creates the organization (named after the company), an Admin login for the requester, a signed activation code (same format as the licence generator, tied to that organization, starting today) and a seat for the admin. The requester gets an email with a 72-hour link to choose a password.
4. After the last trial day the existing login gate refuses the seat — no clean-up job. The Trial Requests page shows Active / Expired.
