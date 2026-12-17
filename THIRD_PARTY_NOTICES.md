# Third-party notices

The dashboard ships three front-end files unmodified, so it works offline without a build step. Check them with
`sha256sum ajs/static/vendor/*`.

## Pico CSS 2.0.6 — `ajs/static/vendor/pico.min.css`

https://picocss.com — MIT License. Copyright (c) 2019-2024 Pico.
Upstream file: `@picocss/pico@2.0.6/css/pico.min.css`, unmodified.
SHA-256: `dd5fd5591afd81ee21dcc117ad85c014dc3f1f19dc2d7b7d101ea0acc29274c2`

## Chart.js 4.4.1 — `ajs/static/vendor/chart.umd.min.js`

https://www.chartjs.org — MIT License. Copyright (c) 2014-2022 Chart.js Contributors (upstream LICENSE;
the file header says "(c) 2023 Chart.js Contributors").
Upstream file: `chart.js@4.4.1/dist/chart.umd.js`, unmodified, renamed to `chart.umd.min.js`. Its source map
is not shipped.
SHA-256: `74401d738dd3e03ee5dfb3b6841210fe2c4ead8a960c4011ca4ba0b78a9fd8f3`

## htmx 2.0.4 — `ajs/static/vendor/htmx.min.js`

https://htmx.org — Zero-Clause BSD (0BSD), by the htmx contributors. No attribution required.
Upstream file: `htmx.org@2.0.4/dist/htmx.min.js`, unmodified.
SHA-256: `e209dda5c8235479f3166defc7750e1dbcd5a5c1808b7792fc2e6733768fb447`

---

### MIT License (Pico CSS, Chart.js)

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the "Software"), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge, publish, distribute,
sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES
OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

### Zero-Clause BSD (htmx)

Permission to use, copy, modify, and/or distribute this software for any purpose with or without
fee is hereby granted.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS
SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE
AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT,
NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF
THIS SOFTWARE.
