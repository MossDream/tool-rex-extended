# Offline tests

Run `python -m unittest discover -s tests -v` from the project root.
Uses Python's standard library. Covers metric definitions, deterministic BM25,
judgment gating, field ablations, dataset validation and local HTTP endpoints.
Official importer mock tests: `python data/test_import_official.py`.

Optional frontend DOM integration (development only; not a browser layout test):

```bash
npm install --prefix /tmp/toolrex-ui-check --cache /tmp/toolrex-npm-cache jsdom@26 --ignore-scripts
NODE_PATH=/tmp/toolrex-ui-check/node_modules node tests/frontend_dom_test.js
TOOLREX_DATASET=data NODE_PATH=/tmp/toolrex-ui-check/node_modules node tests/frontend_dom_test.js
```

The runner starts/stops the real Python HTTP server, loads actual static assets,
and validates asynchronous UI flows, graphs, safe text insertion and exports.
Dialog/download/scroll platform APIs are shimmed in jsdom. The application does
not require Node or jsdom to run.

`TOOLREX_DATASET` chooses an explicit dataset path. Without it the test uses the
application default. The checks also cover horizontal navigation, standard Chinese
terminology, optional precise definitions, and reopening an evaluated question with
the original settings. They also cover collapsed optional analyses, bilingual display switches, original-query submission, translation source guards, and example-only selection and short/long preset cycling. None of these checks certifies browser layout.

Terminal regression tests cover Chinese display-column alignment, title-only TTY accent, NO_COLOR/redirected output, and hidden terminal fingerprints with unchanged JSON provenance.
