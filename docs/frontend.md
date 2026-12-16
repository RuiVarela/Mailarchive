# Frontend (planned)

Vanilla ES modules and CSS. No dependencies, no build step. Nothing is built yet.

## Layers

```
views ─► components
  └────► api.js (only caller of fetch)
```

## Routes

| Route | View |
|---|---|
| `#/` | All conversations |
| `#/l/<label>` | Conversations with a label |
| `#/t/<thread>` | One conversation |

## Views
- **Threads**: labels sidebar, search, infinite list.
- **Thread**: older messages collapsed, attachments, "Show images" button.
- **Progress**: full page on first ingest; a banner above the old index on later ones.

## Email HTML
Shown in an iframe with `sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"`.

- No `allow-scripts`: scripts cannot run.
- `allow-same-origin` lets the page measure the iframe height.
- Links open in a new tab, without referrer.
