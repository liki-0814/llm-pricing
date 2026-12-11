import copy
import pathlib
import sys
import unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'scripts'))
import build_api
import validate


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.data = build_api.load()

    def model(self, mid):
        return next(m for m in self.data['models'] if m['model_id'] == mid)

    def test_current_data_and_all_response_schemas(self):
        self.assertEqual(validate.validate_data(self.data), [])
        self.assertEqual(validate.validate_api(self.data), [])
        self.assertEqual(build_api.check(self.data), [])

    def test_openai_12h_cache_write_rules(self):
        m = self.model('gpt-5.6-sol')
        self.assertEqual((m['cache_pricing']['explicit_write_12h'], m['pricing_tiers'][0]['cache_pricing']['explicit_write_12h']), (12.5, 25.0))
        self.assertIsNone(m['cache_pricing']['explicit_write_1h'])
        for mutate in (lambda m: m['pricing_tiers'][0].update(cache_pricing=None),
                       lambda m: m['cache_pricing'].update(explicit_write_12h=1.0),
                       lambda m: m['service_tiers'][0]['multipliers'].update(explicit_write_12h=None),
                       lambda m: m['pricing_tiers'][0]['cache_pricing'].update(explicit_write=9.0)):
            d = copy.deepcopy(self.data)
            mutate(next(x for x in d['models'] if x['model_id'] == 'gpt-5.6-sol'))
            self.assertTrue(validate.validate_data(d))

    def test_invalid_calendar_date(self):
        self.data['models'][0]['last_updated'] = '2026-02-31'
        self.assertTrue(validate.validate_data(self.data))

    def test_absent_output_cap_is_documented_not_unknown(self):
        m = self.model('grok-4.7')
        self.assertEqual(m['limits']['max_output_tokens'], 'n/a')
        m['limits']['note'] = None
        self.assertTrue(validate.validate_data(self.data))
        m['limits']['max_output_tokens'] = 'unlimited'
        self.assertTrue(validate.validate_data(self.data))

    def test_missing_price_marker(self):
        self.model('qwen3.8-omni-flash')['unverified_fields'] = []
        self.assertTrue(validate.validate_data(self.data))

    def test_overlapping_tiers(self):
        m = self.model('qwen3.7-flash')
        t = copy.deepcopy(m['pricing_tiers'][0]); t['input_tokens_gt'] = 33000
        t['condition'] = 'input_tokens>33000 and input_tokens<=256000'
        m['pricing_tiers'].append(t)
        self.assertTrue(validate.validate_data(self.data))

    def test_gap_and_condition_mismatch(self):
        m = self.model('qwen3.7-flash'); m['pricing_tiers'][1]['input_tokens_gt'] += 1
        self.assertTrue(validate.validate_data(self.data))

    def test_malformed_missing_and_removed_fields(self):
        for field, value in [('input', float('nan')), ('context_tokens', True), ('features', {})]:
            with self.subTest(field=field):
                d = copy.deepcopy(self.data); d['models'][0][field] = value
                self.assertTrue(validate.validate_data(d))
        del self.data['models'][0]['input']
        self.assertTrue(validate.validate_data(self.data))

    def test_unknown_reference_and_mismatched_reference_price(self):
        m = self.model('kimi-for-coding'); m['price_basis']['reference_model_id'] = 'unknown'
        self.assertTrue(validate.validate_data(self.data))
        m['price_basis']['reference_model_id'] = 'kimi-k2.7-code'; m['input'] = 100
        self.assertTrue(validate.validate_data(self.data))

    def test_documented_reference_multiplier_is_required_and_valid(self):
        m = self.model('grok-4.7-build-fast')
        self.assertEqual(m['price_basis']['reference_multiplier'], 2)
        self.assertEqual(validate.validate_data(self.data), [])
        del m['price_basis']['reference_multiplier']
        self.assertTrue(validate.validate_data(self.data))
        for bad in (0, -1, True, '2', float('inf'), 1.5):
            m['price_basis']['reference_multiplier'] = bad
            self.assertTrue(validate.validate_data(self.data), repr(bad))
        m['price_basis']['reference_multiplier'] = 2
        self.model('grok-4.7')['price_basis']['reference_multiplier'] = 1
        self.assertTrue(validate.validate_data(self.data))

    def test_wrong_response_status_and_type_rejected(self):
        files = build_api.build(self.data)
        files['models.json']['data'][0]['pricing_status']['input'] = 'fake'
        self.assertTrue(validate.validate_api(self.data, files))
        files = build_api.build(self.data); files['models.json']['data'][0]['pricing']['input'] = True
        self.assertTrue(validate.validate_api(self.data, files))

    def test_expired_or_reversed_schedule(self):
        e = self.model('gpt-6-astra-law')['price_schedule'][0]; e['effective_until'] = '2026-10-10'
        self.assertTrue(validate.validate_data(self.data))
        e['effective_until'] = '2026-12-01'; e['effective_from'] = '2026-12-02'
        self.assertTrue(validate.validate_data(self.data))

    def test_missing_schedule_start_and_ambiguous_tier_change(self):
        m = self.model('gemini-3.8-flash')
        e = copy.deepcopy(m['price_schedule'][0]); e['effective_from'] = None
        m['price_schedule'].append(e)
        self.assertTrue(validate.validate_data(self.data))
        m['price_schedule'].pop()
        sol = self.model('gpt-5.6-sol')
        e = {
            'kind': 'promotion', 'effective_from': None, 'effective_until': sol['last_updated'],
            'input': sol['input'] + 1, 'output': sol['output'], 'cached_input': sol['cached_input'],
            'cache_write': sol['cache_write'], 'note': 'test', 'multiplier': None,
            'cache_pricing': {}, 'sources': [sol['source_url']],
        }
        sol['price_schedule'].append(e)
        self.assertTrue(validate.validate_data(self.data))

    def test_version_and_reference_status(self):
        files = build_api.build(self.data)
        versions = {v['meta']['data_version'] for k,v in files.items() if k != 'openapi.json'}
        self.assertEqual(len(versions), 1)
        self.assertEqual(files['models/kimi-for-coding.json']['data']['pricing_status']['input'], 'reference')
        self.assertEqual(files['models/gpt-6-astra.json']['data']['reasoning_effort']['status'], 'partial')
        self.assertEqual(files['models/kimi-k2.7-code.json']['data']['reasoning_effort']['field_status']['default'], 'not_applicable')


    # ---- image / video models ----
    def invalid(self, mid, mutate):
        d = copy.deepcopy(self.data)
        mutate(next(x for x in d['models'] if x['model_id'] == mid))
        return validate.validate_data(d)

    def test_null_price_must_be_listed_as_unverified(self):
        # gpt-6-astra-law has an unknown cache write price: null AND listed in unverified_fields.
        law = self.model('gpt-6-astra-law')
        self.assertIsNone(law['cache_write'])
        self.assertIn('cache_write', law['unverified_fields'])
        errors = self.invalid('gpt-6-astra-law', lambda m: m['unverified_fields'].remove('cache_write'))
        self.assertTrue(any('null price field(s) must be listed in unverified_fields: cache_write' in e for e in errors), errors)
        # any other null price field is held to the same contract
        errors = self.invalid('gpt-6-astra-law', lambda m: m.update(cached_input=None))
        self.assertTrue(any('null price field(s) must be listed in unverified_fields: cached_input' in e for e in errors), errors)

    def test_cache_write_na_requires_vendor_declaration(self):
        # OpenAI bills cache writes, so "n/a" is wrong for gpt-6-astra-law (and any other OpenAI model).
        self.assertTrue(self.data['vendor_billing']['OpenAI']['cache_write_billed'])
        errors = self.invalid('gpt-6-astra-law', lambda m: (m.update(cache_write='n/a'), m['unverified_fields'].remove('cache_write')))
        self.assertTrue(any('cache_write "n/a" requires vendor_billing' in e for e in errors), errors)
        self.assertTrue(self.invalid('claude-opus-5.5', lambda m: m.update(cache_write='n/a')))
        # vendors that declare cache_write_billed=false may keep "n/a"; flipping the declaration makes it an error
        self.assertEqual(self.model('grok-4.7')['cache_write'], 'n/a')
        self.assertFalse(self.data['vendor_billing']['xAI']['cache_write_billed'])
        d = copy.deepcopy(self.data)
        d['vendor_billing']['xAI']['cache_write_billed'] = True
        self.assertTrue(any('cache_write "n/a" requires vendor_billing' in e for e in validate.validate_data(d)))
        # the declaration itself is required, complete and boolean
        d = copy.deepcopy(self.data)
        del d['vendor_billing']['xAI']
        self.assertTrue(validate.validate_data(d))
        d = copy.deepcopy(self.data)
        d['vendor_billing']['xAI']['cache_write_billed'] = 'no'
        self.assertTrue(validate.validate_data(d))
        d = copy.deepcopy(self.data)
        del d['vendor_billing']
        self.assertTrue(validate.validate_data(d))

    def test_modality_counts_and_required_field(self):
        counts = {}
        for m in self.data['models']:
            counts[m['modality']] = counts.get(m['modality'], 0) + 1
        self.assertEqual(counts, {'text': 55, 'image': 13, 'video': 9})
        self.assertTrue(all(m.get('media_pricing') is None for m in self.data['models'] if m['modality'] == 'text'))
        self.assertTrue(self.invalid('grok-4.7', lambda m: m.pop('modality')))
        self.assertTrue(self.invalid('grok-4.7', lambda m: m.update(modality='audio')))
        # a text model may not carry media pricing, and a media model must
        self.assertTrue(self.invalid('grok-4.7', lambda m: m.update(media_pricing=copy.deepcopy(self.model('grok-imagine-image-2.0')['media_pricing']))))
        self.assertTrue(self.invalid('grok-imagine-image-2.0', lambda m: m.update(media_pricing=None)))

    def test_media_models_use_neutral_text_fields(self):
        files = build_api.build(self.data)
        for mid in ('grok-imagine-image-2.0', 'gpt-image-2.5-flare', 'wan3.0-video'):
            m = files['models/%s.json' % mid]['data']
            self.assertEqual(m['unit'], 'see_media_pricing')
            self.assertTrue(all(v is None for v in m['pricing'].values()))
            self.assertTrue(all(v == 'not_applicable' for v in m['pricing_status'].values()))
            self.assertIsNotNone(m['media_pricing'])
        self.assertIsNone(files['models/grok-4.7.json']['data']['media_pricing'])
        self.assertEqual(files['models.json']['meta']['modality_counts'], {'text': 55, 'image': 13, 'video': 9})
        for k in ('text', 'image', 'video'):
            self.assertTrue(all(o['modality'] == k for o in files['modalities/%s.json' % k]['data']))

    def test_unverified_media_fields_are_listed(self):
        gpt = self.model('gpt-image-2.5-flare')
        self.assertEqual(gpt['media_pricing']['image_prices'], [])
        self.assertIn('media_pricing.image_prices', gpt['unverified_fields'])
        omni = self.model('gemini-omni-1.1-flash')
        self.assertIn('media_pricing.video_prices.1080p.any.standard', omni['unverified_fields'])
        self.assertTrue(self.invalid('gemini-omni-1.1-flash', lambda m: m['unverified_fields'].remove('media_pricing.video_prices.1080p.any.standard')))
        # a null price that is not listed as unverified must be rejected
        self.assertTrue(self.invalid('grok-imagine-image-2.0', lambda m: m['media_pricing']['image_prices'][0].update(price=None)))

    def test_invalid_media_prices_rejected(self):
        self.assertTrue(self.invalid('grok-imagine-image-2.0', lambda m: m['media_pricing']['image_prices'][0].update(price=-1)))
        self.assertTrue(self.invalid('grok-imagine-image-2.0', lambda m: m['media_pricing']['image_prices'][0].update(price='0.04')))
        self.assertTrue(self.invalid('grok-imagine-video-1.5', lambda m: m['media_pricing']['video_prices'][0].update(price_per_second=True)))
        self.assertTrue(self.invalid('grok-imagine-video-1.5', lambda m: m['media_pricing'].update(input_image_price=-0.01)))
        self.assertTrue(self.invalid('gpt-image-2.5-flare', lambda m: m['media_pricing']['token_pricing']['standard'].update(image_output=-1)))
        self.assertTrue(self.invalid('grok-imagine-video-1.5', lambda m: m['media_pricing'].update(output_kind='image')))
        self.assertTrue(self.invalid('grok-imagine-video-1.5', lambda m: m['price_basis'].update(type='reference')))

    def test_duplicate_and_conflicting_media_rows_rejected(self):
        self.assertTrue(self.invalid('grok-imagine-image-2.0', lambda m: m['media_pricing']['image_prices'].append(copy.deepcopy(m['media_pricing']['image_prices'][0]))))
        self.assertTrue(self.invalid('grok-imagine-video-1.5', lambda m: m['media_pricing']['video_prices'].append(copy.deepcopy(m['media_pricing']['video_prices'][0]))))
        def mix_audio(m):
            e = copy.deepcopy(m['media_pricing']['video_prices'][0]); e['audio'] = 'with_audio'
            m['media_pricing']['video_prices'].append(e)
        self.assertTrue(self.invalid('grok-imagine-video-1.5', mix_audio))
        self.assertTrue(self.invalid('grok-imagine-image-2.0', lambda m: m['media_pricing']['video_prices'].append(copy.deepcopy(self.model('grok-imagine-video-1.5')['media_pricing']['video_prices'][0]))))
        self.assertTrue(self.invalid('wan3.0-video', lambda m: m['media_pricing']['video_prices'].append(dict(copy.deepcopy(m['media_pricing']['video_prices'][0]), tier='batch'))))

    def test_token_equivalent_price_must_match_token_rate(self):
        banana = self.model('gemini-nano-banana-2.1')
        row = next(e for e in banana['media_pricing']['image_prices'] if e['tier'] == 'standard' and e['size'] == '1k')
        self.assertAlmostEqual(row['price'], row['tokens'] * banana['media_pricing']['token_pricing']['standard']['image_output'] / 1e6, places=4)
        def bad(m):
            next(e for e in m['media_pricing']['image_prices'] if e['tier'] == 'standard' and e['size'] == '1k')['price'] = 0.05
        self.assertTrue(self.invalid('gemini-nano-banana-2.1', bad))
        self.assertTrue(self.invalid('gemini-nano-banana-2.1', lambda m: m['media_pricing'].update(token_pricing=None)))

    def test_media_sources_and_promotion(self):
        self.assertTrue(self.invalid('grok-imagine-image-2.0', lambda m: m['media_pricing'].update(sources=[])))
        wan = self.model('wan3.0-video')
        self.assertIsNone(wan['media_pricing']['promotion'])
        self.assertEqual(wan['last_updated'], '2026-12-03')
        self.assertEqual(wan['media_pricing']['video_prices'][1]['price_per_second'], 0.1)  # list price unchanged
        self.assertTrue(self.invalid('wan3.0-video', lambda m: m['media_pricing'].update(promotion={'discount_percent': 30, 'effective_until': '2026-01-01', 'note': 'stale'})))

    def test_stale_or_missing_modality_files_detected(self):
        files = build_api.build(self.data)
        files['modalities/image.json']['data'].pop()
        self.assertTrue(validate.validate_api(self.data, files))
        files = build_api.build(self.data)
        files['modalities/video.json']['data'][0]['modality'] = 'image'
        self.assertTrue(validate.validate_api(self.data, files))
        files = build_api.build(self.data)
        files['models.json']['data'][0]['modality'] = 'video'
        self.assertTrue(validate.validate_api(self.data, files))


if __name__ == '__main__':
    unittest.main()


class MediaScheduleTests(unittest.TestCase):
    def setUp(self):
        self.data = build_api.load()

    def omni(self, d=None):
        return next(m for m in (d or self.data)['models'] if m['model_id'] == 'gemini-omni-1.1-flash')

    def invalid(self, mutate):
        d = copy.deepcopy(self.data)
        mutate(self.omni(d))
        return validate.validate_data(d)

    def test_media_model_may_carry_dated_schedule(self):
        self.assertEqual(validate.validate_data(self.data), [])
        mp = self.omni()['media_pricing']
        self.assertEqual(mp['token_pricing']['standard']['video_output'], 17.5)
        e, = mp['price_schedule']
        self.assertEqual((e['kind'], e['effective_from'], e['token_pricing']['standard']), ('scheduled_decrease', '2026-12-10', {'video_output': 12}))
        api = build_api.build(self.data)['models/gemini-omni-1.1-flash.json']['data']['media_pricing']
        self.assertEqual(api['price_schedule'][0]['token_pricing']['standard'], {'video_output': 12})
        self.assertEqual(build_api.build(self.data)['models/grok-imagine-video-1.5.json']['data']['media_pricing']['price_schedule'], [])

    def test_schedule_overlay_by_date(self):
        mp = self.omni()['media_pricing']
        before, after = build_api.apply_media_schedule(mp, '2026-12-09'), build_api.apply_media_schedule(mp, '2026-12-10')
        self.assertEqual(build_api.apply_media_schedule(mp, '2026-12-03')['token_pricing']['standard']['video_output'], 17.5)
        self.assertEqual(before['token_pricing']['standard']['video_output'], 17.5)
        self.assertEqual(after['token_pricing']['standard']['video_output'], 12)
        self.assertEqual({k: v for k, v in after['token_pricing']['standard'].items() if k != 'video_output'},
                         {k: v for k, v in before['token_pricing']['standard'].items() if k != 'video_output'})
        self.assertEqual(next(r for r in after['video_prices'] if r['resolution'] == '720p')['price_per_second'], 0.07)
        self.assertEqual(mp['token_pricing']['standard']['video_output'], 17.5)  # not mutated

    def test_invalid_media_schedules_rejected(self):
        s = lambda m: m['media_pricing']['price_schedule'][0]
        self.assertTrue(self.invalid(lambda m: s(m).update(kind='promotion')))
        self.assertTrue(self.invalid(lambda m: s(m).update(kind='scheduled_increase')))
        self.assertTrue(self.invalid(lambda m: s(m).update(effective_from=None)))
        self.assertTrue(self.invalid(lambda m: s(m).update(effective_from='2026-11-01')))
        self.assertTrue(self.invalid(lambda m: s(m).update(effective_until='2026-12-01')))
        self.assertTrue(self.invalid(lambda m: s(m).update(bogus=1)))
        self.assertTrue(self.invalid(lambda m: s(m)['token_pricing']['standard'].update(video_output=-1)))
        self.assertTrue(self.invalid(lambda m: s(m)['token_pricing'].update(batch={'video_output': 6})))
        self.assertTrue(self.invalid(lambda m: s(m)['token_pricing'].update(standard={})))
        self.assertTrue(self.invalid(lambda m: s(m)['video_prices'][1].update(price_per_second=0.1)))  # 5792 x $12 != $0.10
        self.assertTrue(self.invalid(lambda m: s(m)['video_prices'][0].update(resolution='8k')))
        self.assertTrue(self.invalid(lambda m: s(m)['video_prices'].append(copy.deepcopy(s(m)['video_prices'][0]))))
        self.assertTrue(self.invalid(lambda m: s(m).update(sources=['https://example.com/x'])))
        self.assertTrue(self.invalid(lambda m: m['media_pricing']['price_schedule'].append(copy.deepcopy(s(m)))))

    def test_text_price_schedule_unchanged(self):
        m = next(x for x in self.data['models'] if x['model_id'] == 'gpt-6-astra-law')
        self.assertEqual(m['price_schedule'][0]['kind'], 'promotion')
        self.assertEqual(set(build_api.schedule_obj(m['price_schedule'][0])),
                         {'kind', 'effective_from', 'effective_until', 'input', 'output', 'cached_input', 'cache_write',
                          'note', 'multiplier', 'cache_pricing', 'sources'})
        sol = next(x for x in self.data['models'] if x['model_id'] == 'gpt-5.6-sol')
        self.assertEqual(sol['price_schedule'], [])
