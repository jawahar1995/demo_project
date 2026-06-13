# `data-testid` Convention

This is a one-page contract for the `data-testid` attributes shipped on
Greenlight's React surface. The `e1_tester` automation agent and our
own jest tests grep the DOM by `data-testid`, so consistency here
directly determines how easy a new feature is to test.

## When to add `data-testid`

YES, add one on:

- Every interactive element a user can click / type into (buttons,
  links, form inputs, dropdowns, menu items, dialog open/close, retry
  buttons).
- Every state-changing affordance (filters, sorts, pagination
  cursors, toggle switches).
- Every "important info" element a tester or analytics needs to
  read by selector — balances, status badges, count labels, error
  banners, toast roots.

NO, don't add one on:

- Pure layout wrappers (`<div className="grid">`).
- Decorative icons that have no role beyond visual hint.
- Generated rows where the parent already carries a stable testid and
  the row position is sufficient — instead, use a single testid on the
  *type* (e.g. `data-testid="project-card"`) and rely on `count`-style
  assertions rather than per-row uniqueness.

## Naming pattern

`<surface>-<element>-<role?>` in **kebab-case**.

- `<surface>` is the page or feature concept (e.g. `projects`,
  `dashboard`, `execution`, `settings`).
- `<element>` is the visible UI element (`search-input`, `sort-select`,
  `card`, `retry`).
- `<role>` is optional — only add it if there are multiple instances of
  the same element on the same surface (e.g. `projects-sort-recent`,
  `projects-sort-name`).

Examples:

| Good | Bad | Why |
|---|---|---|
| `projects-search-input` | `searchInput` | camelCase, no surface |
| `error-retry` | `retry-btn-1` | numeric suffixes drift |
| `project-card` | `project-card-${id}` for every row | ID-suffixed = unstable, hard to count |
| `query-error-401` | `auth-error-401-redirect-banner` | over-long |

## Same testid on N elements is fine

When you have a list (project cards, execution rows, ticket items),
**use the same testid on every list item**. Testers count them:

```js
expect(screen.queryAllByTestId("project-card")).toHaveLength(7);
```

If you need to target a *specific* item, use a secondary attribute
like `data-project-id={p.id}`:

```js
screen.getByTestId("project-card", { selector: `[data-project-id="${id}"]` });
```

This keeps the testid stable while still allowing per-row addressing
when (rarely) needed.

## Don't use `data-testid` for styling

`data-testid` is a contract with tests. Styling with it (`[data-testid=foo] {…}`)
couples your CSS to test names. Use a class instead.

## Required testids per surface (Phase 7.2 baseline)

These are the testids that **must** exist on each surface as of Phase 7.2.
Any new feature is free to add more.

### `/projects` (list)
- `projects-page`, `create-project-btn`, `projects-toolbar`,
  `projects-search-input`, `projects-sort-select`,
  `projects-count-label`, `project-card`, `project-skeleton`,
  `no-projects-empty`, `projects-no-match`, `error-retry`,
  `query-error-401`, `query-error-403`, `query-error-404`,
  `query-error-retry`.

### `/projects/:id`
- `project-detail-page` (planned), the existing per-tab testids stay.

### `/projects/:id/executions/:execId`
- `execution-detail-page` (planned), per-case-run row testids stay.

### `/dashboard`
- existing stat-card testids stay. Loading skeletons (planned).

### Global
- `error-boundary-fallback`, `error-boundary-retry` (from
  `ErrorBoundary.jsx`).
- `query-error-{401,403,404,retry}` (from `QueryErrorBoundary.jsx`).

## Lifecycle

When you remove or rename a testid:

1. Grep the repo: `rg "data-testid=\"<old-name>\""` — if any test or
   `e1_tester` script references it, update them in the same PR.
2. Add the new testid to the surface section above so future
   contributors see the contract.
