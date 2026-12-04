const test = require('node:test');
const assert = require('node:assert/strict');
const { availability, earliestDateInstant } = require('../assets/availability.js');
const { estimate } = require('../assets/client.js');
const cases = require('./fixtures/lifecycle-cases.json');

function frozenEstimateModel(lifecycle) {
  // Synthetic API-shaped model. Not a copy of the published argon record.
  return {
    id: 'fixture-scheduled-date',
    modality: 'text',
    last_updated: '2026-12-01',
    pricing: { input: 1, output: 2, cached_input: null, cache_write: null },
    cache_pricing: { implicit_read: null, explicit_read: null, explicit_write: null, explicit_write_1h: null, explicit_write_12h: null, storage_per_1M_tokens_hour: null },
    pricing_tiers: [],
    service_tiers: [],
    price_schedule: [],
    limits: { context_length: 100000, max_output_tokens: 10000 },
    context_length: 100000,
    billing: { channel: 'pay_as_you_go', price_type: 'current', region: null, cached_input_type: 'unspecified', note: 'fixture' },
    price_basis: { type: 'official', reference_model_id: null, sources: ['https://example.org/official-deprecation'], note: 'fixture' },
    lifecycle
  };
}

test('UTC+14 midnight on 2026-12-15 is 2026-12-14T10:00Z', () => {
  assert.equal(earliestDateInstant('2026-12-15'), Date.parse('2026-12-14T10:00:00Z'));
  assert.equal(earliestDateInstant('2026-12-15'), Date.parse('2026-12-15T00:00:00+14:00'));
});

test('frozen lifecycle cases: date-only scheduled cutoff and pending confirmation', () => {
  for (const c of cases) {
    const got = availability({ lifecycle: c.lifecycle }, c.at);
    assert.equal(got.status, c.status, c.name + ' status');
    assert.equal(got.estimable, c.estimable, c.name + ' estimable');
  }
});

test('estimate uses availability and throws MODEL_RETIRED after the date-only cutoff', () => {
  const life = cases.find(c => c.name === 'date-only-at-cutoff').lifecycle;
  const m = frozenEstimateModel(life);
  const before = estimate(m, { inputTokens: 1000, outputTokens: 1000 }, { at: '2026-12-14T09:59:59.999Z' });
  assert.equal(before.unit_prices.input, 1);
  assert.equal(before.unit_prices.output, 2);
  assert.throws(() => estimate(m, { inputTokens: 1000, outputTokens: 1000 }, { at: '2026-12-14T10:00:00Z' }),
    e => e.code === 'MODEL_RETIRED');
  assert.throws(() => estimate(m, { inputTokens: 1000, outputTokens: 1000 }, { at: '2026-12-15' }),
    e => e.code === 'MODEL_RETIRED');
  // Estimate must not consult the route target; prices stay the fixture's own.
  assert.equal(m.lifecycle.routes_to, 'fixture-route-target');
  assert.equal(estimate(m, { inputTokens: 1000, outputTokens: 1000 }, { at: '2026-12-14T09:59:59Z' }).total, 0.003);
});
