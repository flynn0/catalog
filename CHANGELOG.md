# Changelog

## [1.1.0] - 2027-01-01

### Added

- Added Catalog API v1 static endpoints (`/api/v1/catalog.json`, `/api/v1/contributions.json`) conforming to `https://kreier.github.io/catalog/api/v1/openapi.yaml`.
- Added release/tag version lookup (`version` field) to `/api/v1/catalog.json`.
- Added `/api/v1/status.json` via `kreier/status-api/.github/actions/generate-status@main`.
- Added language and license columns plus API links to `index.html`.

### Changed

- Updated `index.html` to consume `/api/v1/catalog.json` while retaining legacy `/repositories.json`.
- Set `fetch-depth: 0` on `actions/checkout@v7` so status metrics report accurate commit history.
- Switched `plugin_languages_sections` to `most-used` to avoid an upstream `lowlighter/metrics@v3.34` crash in `RecentAnalyzer.patches` on push events.

## [1.0.0] - 2027-01-01

### Added

- Added a public repository catalog with creation age, default-branch commit totals, and repository size.
- Added GitHub account overview and language activity metrics.
- Added responsive, separate calendar cards with full-year and full-history commit views.
- Added a monthly GitHub Pages deployment schedule at 03:14 UTC on the first day of each month.
