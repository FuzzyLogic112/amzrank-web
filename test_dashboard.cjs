// Exercise the dashboard's calculations without authenticating or fetching data.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(__dirname + '/index.html', 'utf8');
const calc = html.slice(html.indexOf('function decorate()'), html.indexOf('const tile ='));

function dashboard(rows, prev) {
  const tiles = {};
  const ctx = {
    S: { rows, prev, currency: 'USD' }, SYMBOL: {}, fmtNum: String,
    tile: (name, value) => { tiles[name] = value; }, $: () => ({}),
  };
  const result = vm.runInNewContext(calc + '\nrenderTiles(); decorate()', ctx);
  return { tiles, result };
}

test('only classify arrivals and departures at ranks observed in both snapshots', () => {
  const row = (rank, asin) => ({ rank, asin });
  const { tiles, result } = dashboard(
    [row(1, 'new'), row(3, 'C'), row(4, 'D'), row(5, 'E')],
    [row(1, 'old'), row(2, 'B'), row(4, 'D')],
  );
  assert.equal(tiles['新入榜'], 1);
  assert.equal(result.find(r => r.isGone).asin, 'old');
  assert.equal(result.filter(r => r.isGone).length, 1);
  assert.equal(result.find(r => r.asin === 'C').uncovered, true);
});

test('the median averages the two middle prices and ignores missing values', () => {
  const median = (...prices) => dashboard(prices.map(price => ({ price })), []).tiles['价格中位数'];
  assert.equal(median(3, 9, null, 1, 5), '4');
  assert.equal(median(7, 2, 3), '3');
  assert.equal(median(null), '—');
});
