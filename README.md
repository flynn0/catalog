# catalog

A catalog of all repositories in my account with some statistics.

## Website

The static site is published with [GitHub Pages](https://flynn0.github.io/catalog/). It includes a [Metrics Embed](https://github.com/marketplace/actions/metrics-embed) visualization with an isometric commit calendar and a heatmap covering all available commit-history years.

## GitHub Actions

The [`Deploy static site to GitHub Pages`](.github/workflows/pages.yml) workflow builds and publishes the site. It runs on every push to `main`, daily at 04:17 UTC, or on demand through **Actions → Deploy static site to GitHub Pages → Run workflow**.

The workflow uses these actions:

- [`actions/checkout@v7`](https://github.com/actions/checkout) checks out the repository source.
- [`lowlighter/metrics@v3.34`](https://github.com/marketplace/actions/metrics-embed) generates `metrics.svg` with two calendar plugins: `plugin_isocalendar` renders the full-year isometric calendar, and `plugin_calendar` with `plugin_calendar_limit: 0` renders the heatmap for all years available since the account was created. `output_action: none` keeps the generated file available to the job instead of committing it separately; the workflow copies it into the site before packaging.
- [`actions/configure-pages@v6`](https://github.com/actions/configure-pages) prepares GitHub Pages deployment settings.
- [`actions/upload-pages-artifact@v5`](https://github.com/actions/upload-pages-artifact) packages the site files, including the generated `metrics.svg`.
- [`actions/deploy-pages@v5`](https://github.com/actions/deploy-pages) publishes that artifact to the `github-pages` environment.

The workflow grants `contents: read` for checkout and metrics generation, plus `pages: write` and `id-token: write` for the Pages deployment. The generated calendar is displayed on the homepage and refreshed by each workflow run.
