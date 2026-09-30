# Browser interface

Chinese classroom UI with ranking comparisons, field-removal experiments, tool
profiles, and client-side exports. No build system, CDN, external font, model,
paid API, or package installation is needed. Served by `../app.py`.

## Presentation

The interface takes its visual direction from [MossDream's blog](https://mossdream.github.io/),
checked against its [stylesheet](https://github.com/MossDream/MossDream.github.io/blob/main/src/styles/global.css)
and header/hero source: warm paper, near-black type, brick-red accents, sparse
dots, a centered reading width, large headings, and fine dividing rules.
The application layout and retrieval illustration are independently written;
no blog artwork, assets, dependencies, or content are redistributed.

Navigation is horizontal. Results and profiles use open lists rather than a
stack of rounded cards. Visible controls use short Chinese labels; exact metric
names and definitions remain available in tooltips and the expandable explanation.
Graphs, source information, field evidence, and export schemas are preserved.

## Checks

`node --check static/app.js` checks syntax. The optional real-API DOM test is
explained in `../tests/README.md`. It checks behavior, not browser layout.
The final page still needs a visual check in a real browser.
