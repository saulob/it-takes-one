# it-takes-one-bug-report

The Cloudflare Worker that receives the bug reports of the It Takes One launcher and serves their dashboard.

```powershell
npm test                              # Node.js 22.13 or newer, no network
node local/server.js --port 8787      # the service on this PC only
```

Structure, limits, publishing and the dashboard: [docs/BUG_REPORTS.md](../../docs/BUG_REPORTS.md).
