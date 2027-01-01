# catalog

A catalog of my public repositories with some statistics.

## Website

The static site is published with [GitHub Pages](https://flynn0.github.io/catalog/). It includes a responsive, side-by-side view of the current-year isometric commit calendar and a heatmap covering all available commit-history years, plus account and language metrics from [Metrics Embed](https://github.com/marketplace/actions/metrics-embed). The repository table lists public repositories owned by `flynn0`, their creation age, default-branch commit count, and GitHub-reported size.

## GitHub Actions

The [`Deploy static site to GitHub Pages`](.github/workflows/pages.yml) workflow builds and publishes the site. It runs on every push to `main`, on the first day of each month at 03:14 UTC, or on demand through **Actions → Deploy static site to GitHub Pages → Run workflow**. The build retrieves repository metadata and default-branch commit totals from the public GitHub API, then generates the static repository catalog.

The workflow uses these actions:

- [`actions/checkout@v7`](https://github.com/actions/checkout) checks out the repository source.
- [`lowlighter/metrics@v3.34`](https://github.com/marketplace/actions/metrics-embed) generates separate SVGs for the account overview, languages activity, full-year isometric calendar, and full-history commit calendar. `plugin_calendar_limit: 0` includes all available contribution-history years, including the current year. `output_action: none` keeps each generated file available to the job instead of committing it separately.
- [`actions/configure-pages@v6`](https://github.com/actions/configure-pages) prepares GitHub Pages deployment settings.
- [`actions/upload-pages-artifact@v5`](https://github.com/actions/upload-pages-artifact) packages the homepage, repository data, and generated metric SVGs.
- [`actions/deploy-pages@v5`](https://github.com/actions/deploy-pages) publishes that artifact to the `github-pages` environment.

The workflow grants `contents: read` for checkout and metrics generation, plus `pages: write` and `id-token: write` for the Pages deployment. Metrics and repository statistics are refreshed by each workflow run.
