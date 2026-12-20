# Changelog

## 0.1.0 (2026-12-20)

First release.

- `stringify`, `parse` and `unflatten`, matching devalue 6.0.4, with custom
  `reducers` / `revivers`.
- Dates (including invalid ones), `undefined`, NaN / Infinity / -0, bigints,
  Maps, Sets, arrays with holes and sparse arrays, regular expressions, URLs,
  URLSearchParams, boxed primitives, null-prototype objects, typed arrays,
  DataViews and ArrayBuffers (shared buffers stay shared), Temporal values,
  and repeated or circular references.
- `stringify` writes the same text devalue writes, including its escaping
  of `<`, U+2028 and U+2029. Checked against devalue on thousands of random
  values, both ways.
