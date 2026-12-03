# DentalReach AI — dashboard

The Next.js (App Router) dashboard for DentalReach AI. Setup, configuration and the full feature list are in the [root README](../README.md).

```bash
pnpm install
pnpm dev        # http://localhost:3000
pnpm lint
pnpm build
```

- All data comes from the FastAPI backend at `NEXT_PUBLIC_API_URL`, which is read from the repository's root `.env`. It is the only environment value exposed to the browser.
- Authentication uses the backend's httpOnly cookie. No tokens or secrets are ever stored in browser JavaScript.
- Live research progress uses Server-Sent Events (`src/hooks/use-project-events.ts`).
