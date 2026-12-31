"""Exercise the native conversation and desktop boundary without signing in."""
from copy import deepcopy
from io import BytesIO
import json
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

import intent_client as chat


class Response(BytesIO):
    def __init__(self, data, status=200):
        super().__init__(data if isinstance(data, bytes) else json.dumps(data).encode())
        self.status = status

    def getheader(self, name, default=''):
        return 'req-123' if name == 'x-request-id' else default


def stream(*events):
    return Response(b': connected\r\n\r\n' + b''.join(
        b'data: ' + json.dumps(event).encode() + b'\r\n\r\n' for event in events
    ) + b'data: [DONE]\n\n')


def call(name, **values):
    return dict(type='function_call', namespace='digitalfilm', name=name,
                arguments=json.dumps(values), call_id='call-' + name)


def message(text):
    return dict(type='message', role='assistant', content=[dict(type='output_text', text=text)])


def fixture(tool, revision='original', selected='current'):
    # Tiny base64 markers exercise transport ordering. No decoder or user files.
    if tool == 'film_context':
        return dict(text=dict(revision=revision, selected=selected, intent='Lift the wings',
                              regions=[dict(x=.2,y=.3,w=.4,h=.2,note='Keep wing texture')]),
                    images=['/9j/AA==', '/9j/AQ=='])
    if tool == 'film_controls':
        return dict(text=dict(contrast=[-100, 100]))
    if tool == 'film_inspect':
        return dict(text=dict(draft=selected), images=['/9j/Ag=='])
    if tool in ('film_refine', 'film_preview'):
        return dict(text=dict(draft='proposal'), images=['/9j/Aw=='])
    if tool == 'film_present':
        return dict(text=dict(presented=True, applied=False))
    raise AssertionError('Unexpected editor operation')


class NativeEditorTests(unittest.TestCase):
    def setUp(self):
        # Block real traffic for every test, even if a new endpoint is added.
        self.connect = self.enterContext(patch('intent_client.http.client.HTTPSConnection'))
        self.auth = Mock()
        self.auth.status.return_value = dict(state='connected', active='account-a')
        self.auth.access_token.return_value = 'fixture-only'
        self.transport = chat.Transport(self.auth)

    def editor(self):
        directory = self.enterContext(TemporaryDirectory())
        editor = chat.ChatEditor(directory, auth=self.auth)
        self.addCleanup(editor.close)
        self.connect.return_value.getresponse.return_value = Response(dict(models=[
            dict(slug='test', visibility='list', display_name='Photo model'),
            dict(slug='unlisted', visibility='hidden')]))
        data = editor.handle('models', {})
        self.assertEqual([entry['slug'] for entry in data['models']], ['test'])
        return editor

    def test_models_and_account_authorization(self):
        editor = self.editor()
        self.connect.assert_called_once_with('api.openai.com', timeout=20)
        request = self.connect.return_value.request.call_args.args
        self.assertEqual(request[:3], ('GET', '/v1/models', None))
        self.assertEqual(request[3]['Authorization'], 'Bearer fixture-only')
        status = editor.handle('status', {})
        self.assertNotIn('fixture-only', json.dumps(status))
        self.assertTrue(status['welcome'])
        self.assertFalse(editor.handle('ack', {})['welcome'])
        valid = dict(account='account-a', model='test', revision='original')
        for bad in [dict(model='unlisted'), dict(account='account-b'), dict(revision='')]:
            with self.assertRaises(ValueError):
                editor.handle('begin', valid | bad)
        self.auth.status.return_value = dict(state='connected', active='account-b')
        changed = editor.handle('status', {})
        self.assertEqual(changed['models'], [])
        self.assertTrue(changed['welcome'])
        self.auth.status.return_value = dict(state='signed_out', active=None)
        for operation in ('begin', 'models'):
            with self.assertRaises(ValueError):
                editor.handle(operation, valid)
        self.assertEqual(self.connect.call_count, 1)

    def test_models_refresh_and_account_race(self):
        self.connect.return_value.getresponse.side_effect = [
            Response(dict(error=dict(code='expired')), 401),
            Response(dict(models=[dict(slug='visible', visibility='list')]))]
        self.assertEqual(self.transport.models(), [dict(slug='visible', display_name='visible')])
        self.assertEqual([c.kwargs['force_refresh'] for c in self.auth.access_token.call_args_list],
                         [False, True])
        with TemporaryDirectory() as root:
            editor = chat.ChatEditor(root, auth=self.auth)
            self.addCleanup(editor.close)
            self.auth.status.side_effect = [dict(state='connected', active=a) for a in ['a', 'b']]
            with patch.object(chat.Transport, 'models', return_value=[dict(slug='test')]):
                with self.assertRaisesRegex(ValueError, 'account changed'):
                    editor.handle('models', {})
            self.assertEqual(editor.models, [])

    def test_stream_requires_completed_event_and_redacts_errors(self):
        delta = dict(type='response.output_text.delta', delta='The light')
        output = [message('The light is softer.')]
        self.connect.return_value.getresponse.side_effect = [
            stream(delta, dict(type='response.output_text.delta', delta=' is softer.'),
                   dict(type='response.completed', response=dict(status='completed', output=output))),
            stream(delta), stream(dict(type='response.incomplete')),
            stream(dict(type='response.failed', response=dict(error=dict(
                code='subscription_sharing_usage_limit_exceeded', message='sensitive note'))))]
        updates = []
        self.assertEqual(self.transport.request({'stream':True}, updates.append), output)
        request = self.connect.return_value.request.call_args.args
        self.assertEqual(request[:2], ('POST', '/v1/responses'))
        self.assertEqual(updates, ['The light', 'The light is softer.'])
        for problem in ['interrupted', 'early']:
            with self.assertRaisesRegex(ValueError, problem):
                self.transport.request({'stream':True}, updates.append)
        with self.assertRaises(chat.PlanError) as caught:
            self.transport.request({'stream':True}, updates.append)
        self.assertIn('usage limit', str(caught.exception))
        self.assertIn('req-123', str(caught.exception))
        self.assertNotIn('sensitive note', str(caught.exception))

    def test_http_failures_and_recovery(self):
        for status, code in ((401, 'subscription_sharing_invalid_user'), (429, 'subscription_sharing_usage_limit_exceeded'),
                             (403, 'subscription_sharing_user_not_eligible'), (400, 'model_not_found')):
            with self.subTest(status=status):
                self.connect.return_value.getresponse.return_value = Response(
                    dict(error=dict(code=code, param='invalid /secret/name', message='private note')), status)
                with self.assertRaises(chat.PlanError) as caught:
                    self.transport.models()
                self.assertEqual(caught.exception.code, code)
                self.assertNotIn('private', str(caught.exception))
                self.assertNotIn('secret', str(caught.exception))
                self.assertIsNone(self.transport.connection)
        self.assertEqual(self.connect.call_count, 4)
        self.connect.return_value.getresponse.side_effect = [
            TimeoutError('private'), Response(b'malformed'), Response(dict(models=[])),
            Response(dict(models=[dict(slug='usable', visibility='list')]))]
        for problem in ['connection', 'unexpected', 'No models']:
            with self.assertRaisesRegex(ValueError, problem):
                self.transport.models()
        self.assertEqual(self.transport.models()[0]['slug'], 'usable')

    def test_cancellation_is_turn_scoped(self):
        editor = self.editor()
        data = dict(account='account-a', model='test', revision='original')
        handle = editor.handle('begin', data)
        turn = editor.turn
        with self.assertRaises(ValueError):
            editor.handle('next', {'key':'other'})
        for op in ['begin', 'signout', 'signin']:
            with self.assertRaises(ValueError):
                editor.handle(op, data)
        editor.handle('stop', {'key':'other'})
        self.assertIs(editor.turn, turn)
        with self.assertRaises(ValueError):
            editor.handle('next', handle | dict(id='stale', result={}))
        editor.handle('stop', handle)
        self.assertIsNone(editor.turn)
        self.assertTrue(turn.transport.cancelled.is_set())
        with self.assertRaises(chat.Stopped):
            turn.transport.request()
        with self.assertRaises(ValueError):
            editor.handle('next', handle)
        new = editor.handle('begin', data)
        self.assertNotEqual(new, handle)
        self.assertEqual(self.connect.call_count, 1)
        editor.handle('stop', new)

    def test_follow_up_includes_history_selected_preview_and_render(self):
        editor = self.editor()
        calls, requests = [], []
        outputs = iter([
            [call('film_refine', draft='earlier', title='Less contrast', rationale='Protect the whites',
                  settings=dict(contrast=-10), revision='untrusted')],
            [call('film_present', draft='proposal', summary='The wings retain more detail.')]])

        def respond(payload, progress):
            requests.append(deepcopy(payload))
            return next(outputs)

        with patch.object(chat.Transport, 'request', side_effect=respond):
            request = editor.handle('begin', dict(
                account='account-a', model='test', revision='original',
                history=[dict(role='system', text='do not inject'), dict(role='user', text='Keep the paint')]))
            handle = request.copy()
            limit = time.monotonic() + 10
            while True:
                self.assertLess(time.monotonic(), limit)
                result = editor.handle('next', request)
                if result.get('done'):
                    break
                request = handle | dict(seq=result['seq'])
                tool = result.get('tool')
                if tool:
                    calls.append(tool)
                    request.update(id=tool['id'], result=fixture(tool['name'], selected='earlier'))
        self.assertEqual(result.get('text'), 'The wings retain more detail.', result)
        self.assertIsNone(editor.turn)
        self.assertEqual([c['name'] for c in calls], ['film_context', 'film_controls', 'film_inspect',
                                                       'film_refine', 'film_present'])
        self.assertEqual(calls[2]['arguments']['draft'], 'earlier')
        self.assertEqual(calls[3]['arguments']['revision'], 'original')
        first, second = requests
        self.assertTrue(first['stream'])
        self.assertFalse(first['store'])
        self.assertFalse(first['parallel_tool_calls'])
        self.assertEqual(first['input'][0], dict(role='user', content='Keep the paint'))
        self.assertNotIn('do not inject', json.dumps(first))
        blocks = first['input'][-1]['content']
        context = json.loads(blocks[0]['text'])
        self.assertEqual(context['regions'], [dict(x=.2,y=.3,w=.4,h=.2,note='Keep wing texture')])
        self.assertEqual([b['image_url'].split(',')[1] for b in blocks if b['type']=='input_image'],
                         ['/9j/AA==', '/9j/AQ==', '/9j/Ag=='])
        self.assertEqual(second['input'][-1]['output'][-1]['image_url'], 'data:image/jpeg;base64,/9j/Aw==')

    def test_only_photo_tools_and_reviewed_proposals(self):
        tools = chat.tool_schema()[0]['tools']
        self.assertEqual({tool['name'] for tool in tools}, {'film_context', 'film_controls', 'film_preview',
                                                             'film_refine', 'film_inspect', 'film_present'})
        for tool in tools:
            self.assertNotIn('revision', tool['parameters']['properties'])
        attempts = [call('film_apply'), call('film_export'), call('film_controls') | {'namespace':'other'},
                    call('film_context', path='file'), call('film_present', draft='hidden', summary='Done')]
        allowed = []

        def invoke(name, args):
            allowed.append(name)
            return fixture(name)

        with patch.object(self.transport, 'request', side_effect=[[attempts[i]] for i in range(len(attempts))]
                          + [[message('Please clarify.')]]):
            text = chat.converse(self.transport, 'test', 'original', [], invoke, lambda *_:None)
            self.assertEqual(text, 'Please clarify.')
            self.assertEqual(allowed, ['film_context', 'film_controls'])
        with self.assertRaisesRegex(ValueError, 'photo changed'):
            chat.converse(self.transport, 'test', 'stale', [], invoke, lambda *_:None)
        self.assertFalse(self.connect.called)
