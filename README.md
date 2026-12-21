# purplelink.llc

This repository is the source of [purplelink.llc](https://purplelink.llc/?utm_source=github&utm_medium=referral&utm_campaign=hub-site-readme&utm_content=site-readme-github-261209), the website of Purplelink LLC. Purplelink makes native Mac apps, paid manuscript checks for academics, and free browser tools and guides for LaTeX and BibTeX. The code is public so anyone can see how the free tools handle their files.

## What is here

- `site/`: the static site (plain HTML, CSS and JavaScript, no framework), served by Netlify.
- `netlify/functions/`: Netlify functions for checkout, downloads, license keys and first-party analytics (counts only, no cookies beyond one attribution cookie).
- `backend/`: the Modal app behind the LaTeX tools (compile, diff, BibTeX validation, Word conversion) and the paid manuscript checks. Files uploaded to the free LaTeX tools sit in a temporary folder while the job runs and are deleted afterward.
- `site-tests/` and `netlify/tests/`: the tests that run on every pull request.
- `scripts/`: build and maintenance scripts (feeds, social cards, sitemaps).

## Run it locally

```bash
python3 -m http.server 8000 --directory site
```

Then open http://localhost:8000. Pages that call a Netlify function or the Modal backend need those services, so the tools will not run locally.

Tests:

```bash
python3 -m pytest -q site-tests
npm ci && node --experimental-test-module-mocks --test netlify/tests/*.test.mjs
```

## License

There is no open-source license for this repository: the code is public to read, not licensed for reuse. The open-source Purplelink projects are [moderntex-check](https://github.com/purplelink-llc/moderntex-check) (MIT), [buddy](https://github.com/purplelink-llc/buddy) (MIT) and [purplelink-zotero](https://github.com/purplelink-llc/purplelink-zotero) (AGPL-3.0).

Bug reports on the site or the tools are welcome as issues, or by email to ben@purplelink.llc.
