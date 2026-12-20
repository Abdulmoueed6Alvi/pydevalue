// Cross-language checks against devalue (JavaScript).
//   node compat.mjs fixtures [n]  -> JSON list of {name, text} written by devalue.stringify
//   node compat.mjs roundtrip     -> reads a JSON list of texts; prints stringify(parse(text))
//                                    for each (null when devalue cannot read it)
// The custom type "Vector" ({x, y}) is reduced to [x, y] on both sides.
import * as devalue from 'devalue';

class Vector {
  constructor(x, y) {
    this.x = x;
    this.y = y;
  }
}
const reducers = { Vector: (v) => v instanceof Vector && [v.x, v.y] };
const revivers = { Vector: ([x, y]) => new Vector(x, y) };

function rng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const KEYS = ['a', 'b', 'x.y', '0', '7', '10', '01', 'é', '', 'constructor', '$id', 'tab\t', '<'];
const STRINGS = ['', 'hello', '<script>', 'ü', '😀', 'line\nbreak', '\ud800', '"q"', '\u2028\u2029', '\\'];

function generate(random, depth, pool) {
  const pick = (list) => list[Math.floor(random() * list.length)];
  const r = random();
  if (pool.length && r < 0.08) return pick(pool);
  if (depth <= 0 || r < 0.45) {
    switch (Math.floor(random() * 17)) {
      case 0: return Math.floor(random() * 2000) - 1000;
      case 1: return (random() - 0.5) * 10 ** Math.floor(random() * 40 - 20);
      case 2: return pick([NaN, Infinity, -Infinity, -0, 0, 2 ** 53 - 1, 1e21, 5e-324]);
      case 3: return pick(STRINGS);
      case 4: return undefined;
      case 5: return null;
      case 6: return random() < 0.5;
      case 7: return BigInt(Math.floor(random() * 1e6)) * BigInt(10) ** BigInt(Math.floor(random() * 20)) * (random() < 0.5 ? -1n : 1n);
      case 8: return random() < 0.1 ? new Date('nope') : new Date(Date.UTC(1000 + Math.floor(random() * 9000), 0, 1) + Math.floor(random() * 3e10));
      case 9: return pick([/a.b/g, /x\/y/i, new RegExp(''), /[/]/msu, /<\/script>/]);
      case 10: return new URL(pick(['https://example.com/a b?x=1#f', 'http://localhost:8080/']));
      case 11: return new URLSearchParams(pick(['a=1&b=2', 'q=hello+world', '']));
      case 12: {
        const buffer = new ArrayBuffer(16);
        new Uint8Array(buffer).set([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 255]);
        return pick([
          new Float32Array([0.1, NaN, -0, Infinity]),
          new Int16Array([1, -2, 300]),
          new Uint8Array([0, 255, 7]),
          new BigInt64Array([1n, -9007199254740993n]),
          new Float64Array(buffer, 8, 1),
          new Uint8Array(buffer, 4, 4),
          new DataView(buffer, 2, 6),
          buffer,
        ]);
      }
      case 13: return pick([Object(5), Object('str'), Object(false), Object(10n), Object(NaN), Object(-0)]);
      case 14: return new Vector(Math.floor(random() * 10), pick(STRINGS));
      case 15: return pick(KEYS);
      default: return 1.5;
    }
  }
  let value;
  switch (Math.floor(random() * 8)) {
    case 0: {
      value = [];
      pool.push(value);
      const n = Math.floor(random() * 5);
      for (let i = 0; i < n; i++) value.push(generate(random, depth - 1, pool));
      if (random() < 0.3) value.length += Math.floor(random() * 3); // trailing holes
      if (random() < 0.3 && value.length) delete value[Math.floor(random() * value.length)];
      break;
    }
    case 1: {
      value = [];
      pool.push(value);
      value[Math.floor(random() * 50)] = generate(random, depth - 1, pool);
      if (random() < 0.5) value[Math.floor(random() * 50)] = generate(random, depth - 1, pool);
      break;
    }
    case 2:
    case 3: {
      value = random() < 0.15 ? Object.create(null) : {};
      pool.push(value);
      const n = Math.floor(random() * 4);
      for (let i = 0; i < n; i++) value[pick(KEYS)] = generate(random, depth - 1, pool);
      break;
    }
    case 4: {
      value = new Set();
      pool.push(value);
      const n = Math.floor(random() * 4);
      for (let i = 0; i < n; i++) value.add(generate(random, depth - 1, pool));
      break;
    }
    case 5: {
      value = new Map();
      pool.push(value);
      const n = Math.floor(random() * 3);
      for (let i = 0; i < n; i++) value.set(generate(random, depth - 1, pool), generate(random, depth - 1, pool));
      break;
    }
    case 6: {
      value = { list: [generate(random, depth - 1, pool)] };
      pool.push(value);
      value.self = random() < 0.5 ? value : value.list;
      break;
    }
    default:
      value = new Vector(generate(random, depth - 1, pool), generate(random, depth - 1, pool));
  }
  return value;
}

function handpicked() {
  const shared = { z: 1 };
  const cyclic = { name: 'c' };
  cyclic.self = cyclic;
  const arr = [];
  arr.push(arr);
  const big = [];
  big[1000000] = 'far';
  const buffer = new ArrayBuffer(8);
  return [
    ['primitives', { a: 1, b: 'two', c: true, d: null, e: [1.5, -3] }],
    ['specials', [undefined, NaN, Infinity, -Infinity, -0, 0]],
    ['date', new Date(Date.UTC(2026, 11, 20, 6, 30, 15, 123))],
    ['invalid-date', new Date('nope')],
    ['bigints', [1n, -123456789012345678901234567890n]],
    ['shared', [shared, { y: shared }, shared]],
    ['cycle', cyclic],
    ['root-cycle', arr],
    ['map-set', new Map([[shared, new Set([1, 'a', shared])]])],
    ['holes', [1, , 3, , ]],
    ['sparse', big],
    ['regexp', [/a\/b/gi, /<\/script>/]],
    ['url', [new URL('https://example.com/a b'), new URLSearchParams('a=1&b=2')]],
    ['boxed', [Object(5), Object('s'), Object(true), Object(7n)]],
    ['null-proto', Object.assign(Object.create(null), { a: 1 })],
    ['typed', [new Uint8Array(buffer, 2, 4), new Float64Array(buffer), new DataView(buffer)]],
    ['strings', ['<script>alert(1)</script>', '\u2028', '\ud800', '😀']],
    ['keys', { b: 1, 10: 2, 2: 3, '': 4 }],
    ['vector', [new Vector(1, 2), new Vector('a', [3])]],
    ['undefined-root', undefined],
    ['string-root', 'hi'],
    ['negative-zero-root', -0],
  ];
}

const mode = process.argv[2];
if (mode === 'fixtures') {
  const out = [];
  for (const [name, value] of handpicked()) out.push({ name, text: devalue.stringify(value, reducers) });
  const count = Number(process.argv[3] ?? 400);
  for (let i = 0; i < count; i++) {
    out.push({ name: `random ${i}`, text: devalue.stringify(generate(rng(2000 + i), 4, []), reducers) });
  }
  process.stdout.write(JSON.stringify(out));
} else if (mode === 'roundtrip') {
  let input = '';
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', (chunk) => (input += chunk));
  process.stdin.on('end', () => {
    const out = JSON.parse(input).map((text) => {
      try {
        return devalue.stringify(devalue.parse(text, revivers), reducers);
      } catch {
        return null;
      }
    });
    process.stdout.write(JSON.stringify(out));
  });
} else {
  console.error('usage: node compat.mjs fixtures|roundtrip');
  process.exit(2);
}
