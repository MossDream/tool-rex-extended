# Offline tests

Run `python -m unittest discover -s tests -v` from the project root.
Uses Python's standard library. Covers metric definitions, deterministic BM25,
judgment gating, field ablations, dataset validation and local HTTP endpoints.
Official importer mock tests: `python data/test_import_official.py`.

Optional frontend DOM integration (development only; not a browser layout test):

```bash
npm install --prefix /tmp/toolrex-ui-check --cache /tmp/toolrex-npm-cache jsdom@26 --ignore-scripts
NODE_PATH=/tmp/toolrex-ui-check/node_modules node tests/frontend_dom_test.js
```

The runner starts/stops the real Python HTTP server, loads actual static assets,
and validates asynchronous UI flows, graphs, safe text insertion and exports.
Dialog/download/scroll platform APIs are shimmed in jsdom. The application does
not require Node or jsdom to run.
