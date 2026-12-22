# Frontend

Vanilla ES modules and CSS, in `src/mailarchive/static/`. No dependencies, no build step.

## Layers

```
main ─► views ─► components
          └────────┴─► ingest.js ─► api.js (only caller of fetch)
```

| File | Role |
|---|---|
| `js/main.js` | Show the view for the route: update the list, or abort the previous view |
| `js/router.js` | `location.hash` to `Route` |
| `js/api.js` | Endpoints and URLs |
| `js/ingest.js` | Start and follow ingestion |
| `js/list-store.js` | Search and loaded pages, per route |
| `js/scroll.js` | Scroll position, per route |
| `js/views/` | `threads`, `thread`, `progress` |
| `js/components/mail-frame.js` | Email HTML in an iframe |

## Routes

| Route | View |
|---|---|
| `#/` | All conversations |
| `#/l/<label>` | Conversations with a label |
| `#/t/<thread>` | One conversation, in the threads view's center |

Any view shows the progress page instead when the API answers 409 (no index).

## Views
- **Threads**: sidebar (Gmail's sections, then the user's labels), search, infinite list. Another label changes only the rows; the page and the sidebar stay. "Back" restores search, pages and scroll.
- **Search help**: the "?" button. Shows the active user. Update `components/search-help.js` when operators change. Its "Reindex" button rebuilds the index; progress shows in the banner.
- **Thread**: replaces the rows once its open email is loaded; the previous view stays meanwhile. Toolbar and sidebar stay. Searching or a label returns to the list; the thread stays until the new rows arrive. Only the last email starts open; its header lists To, Cc, Bcc and labels. Headers toggle on click or Enter/Space; their text is selectable. Bodies load when an email opens; header tinted meanwhile, it expands once loaded, so nothing jumps. Replies show without the quoted original; "Show complete message" shows it all, swapping in once loaded. Attachments below each email.
- **Progress**: full page on first ingest. Later ones show a banner above the old index.
- **Banner**: also offers "Update" when files changed, "Retry" after a failure, and lists warnings until dismissed.

## Email HTML
Shown in an iframe with `sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"`. Keep equal to the CSP in `routes/mail.py`.

- No `allow-scripts`: scripts cannot run.
- `allow-same-origin` lets the page measure the iframe height.
- Iframe as tall as the email; vertical scroll inside it is hidden.
- Links open in a new tab, without referrer.
- Background is always white, also in dark mode: emails assume it.
- The server adds a default sans-serif font; the email's own styles override it.

Elsewhere, mail content is only ever inserted as text. The page's own CSP allows only its own files.

## Tests
`tests/test_ui.py` drives the installed Chrome through Playwright; skipped if either is missing.
