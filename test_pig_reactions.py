import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from io import BytesIO
from urllib.request import urlopen

import pig_reactions as app
import napcat_client


def msg(mid, group='10001', seq=1, sender=123):
    return dict(message_id=mid, group_id=group, real_seq=str(seq), time=100,
                user_id=sender, message_type='group', message=[{'type': 'image', 'data': {}}])


class FakeClient:
    def __init__(self):
        self.rows = [msg(9000, seq=1), msg(-10, seq=2, sender=10002), msg(2, seq=3)]
        self.present = {'-10'}
        self.writes = []

    def call(self, action, **params):
        if action == 'get_group_msg_history':
            if params['group_id'] == '999':
                raise RuntimeError('not in group')
            return {'messages': self.rows}
        if action == 'get_msg':
            return next(m for m in self.rows if str(m['message_id']) == params['message_id'])
        if action == 'fetch_emoji_like':
            return {'emojiLikesList': [{'tinyId': '10002'}] if params['message_id'] in self.present else []}
        if action == 'set_msg_emoji_like':
            assert params['set'] is True and params['emoji_id'] == '46'
            self.writes.append(params['message_id'])
            self.present.add(params['message_id'])
            return {'result': 0}
        raise AssertionError(action)


class Tests(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(groups=['10001'], recent_count=2, account='10002', emoji_id='46', interval_seconds=0)

    def test_latest_sequence_not_short_id_and_all_senders(self):
        rows = FakeClient().rows + [msg(8888, group='wrong', seq=100), msg(2, seq=3)]
        self.assertEqual([m['message_id'] for m in app.select_recent(rows, '10001', 2)], [2, -10])

    def test_preview_never_writes(self):
        c = FakeClient()
        app.execute(c, self.cfg, True)
        self.assertEqual(c.writes, [])

    @patch('pig_reactions.time.sleep')
    def test_duplicate_skipped_and_group_failure_isolated(self, _):
        c = FakeClient()
        self.cfg['groups'] = ['999', '10001']
        results = app.execute(c, self.cfg)
        self.assertEqual(c.writes, ['2'])
        self.assertEqual([r['status'] for r in results], ['failed', 'record_verified', 'already_present'])

    @patch('pig_reactions.time.sleep')
    def test_wrong_group_before_write(self, _):
        c = FakeClient()
        original = c.call
        def call(action, **kw):
            if action == 'get_msg':
                return msg(int(kw['message_id']), group='wrong')
            return original(action, **kw)
        c.call = call
        self.assertTrue(all(r['status'] == 'failed' for r in app.execute(c, self.cfg)))
        self.assertEqual(c.writes, [])

    def test_qr_page_refreshes_from_file(self):
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d) / 'cache'
            cache.mkdir()
            png = cache / 'qrcode.png'
            png.write_bytes(b'first')
            page = app.QRPage(Path(d), '10002')
            try:
                with urlopen(page.url) as r:
                    self.assertIn(b'QQ', r.read())
                with urlopen(page.url + 'qr') as r:
                    self.assertEqual(r.read(), b'first')
                png.write_bytes(b'refreshed')
                with urlopen(page.url + 'qr') as r:
                    self.assertEqual(r.read(), b'refreshed')
                page.state.update(message='logged in', done=True)
                with urlopen(page.url + 'state') as r:
                    self.assertTrue(json.load(r)['done'])
            finally:
                page.close()

    def test_wrong_login_account_rejected(self):
        control = type('Control', (), {})()
        ui = type('UI', (), {'call': lambda self, action: {'isLogin': True} if action.endswith('Status') else {'uin': '111'}})()
        control.WebUI = lambda runtime: ui
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'config'
            p.mkdir(parents=True)
            (p / 'webui.json').write_text('{"port":6099}')
            cfg = dict(self.cfg, napcat_runtime=d)
            with patch('pig_reactions.prepare_environment', return_value={'port': 6099}), \
                    patch('pig_reactions.socket.create_connection'), self.assertRaisesRegex(RuntimeError, '111'):
                app.ensure_login(cfg, control)

    def test_config_paths_are_relative_to_config_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'config.json'
            template = json.loads((app.ROOT / 'config.example.json').read_text())
            template.update(account='10002', groups=['10001', '10001'])
            path.write_text(json.dumps(template))
            cfg = app.read_config(path)
            self.assertEqual(cfg['groups'], ['10001'])
            self.assertEqual(Path(cfg['napcat_runtime']), Path(d) / 'runtime')

    def test_blank_example_cannot_target_real_groups(self):
        with self.assertRaises(ValueError):
            app.read_config(app.ROOT / 'config.example.json')

    def test_client_rejects_remote_host(self):
        with self.assertRaises(ValueError):
            napcat_client.NapCat({'host': 'example.com', 'port': 3000})

    def test_client_rejects_kernel_failure_without_echoing_payload(self):
        client = napcat_client.NapCat({'host': '127.0.0.1', 'port': 3000})
        for code in (False, 1):
            response = BytesIO(json.dumps({'status': 'ok', 'retcode': 0,
                'data': {'result': code, 'message': 'private-payload'}}).encode())
            with patch.object(client.http, 'open', return_value=response):
                with self.assertRaises(RuntimeError) as exc:
                    client.call('set_msg_emoji_like')
                self.assertNotIn('private-payload', str(exc.exception))


if __name__ == '__main__':
    unittest.main()
