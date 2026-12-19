import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board as B


def line(kind, **payload):
    return json.dumps(dict(type=kind, payload=payload)) + '\n'


def message(role, text):
    return line('response_item', type='message', role=role, content=[{'type': 'text', 'text': text}])


class CodexForkTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / 'sessions/2026/01/01'
        self.folder.mkdir(parents=True)
        ctx = patch.multiple(B, CONFIG=str(self.root / 'config'), AUTO=str(self.root / 'auto'))
        ctx.start()
        self.addCleanup(ctx.stop)

    def fork(self, source=None, body='', cwd='/project'):
        sid = str(uuid.uuid4())
        f = self.folder / ('rollout-test-' + sid + '.jsonl')
        meta = dict(id=sid, cwd=cwd, history_mode='paginated')
        if source:
            meta['history_base'] = dict(thread_id=json.loads(source.read_text().splitlines()[0])['payload']['id'],
                                        end_byte_offset=source.stat().st_size,
                                        end_ordinal_exclusive=len(source.read_bytes().splitlines()))
        f.write_text(line('session_meta', **meta) + body)
        return f

    def test_inherits_only_prefix_and_never_repeats_for_delta(self):
        parent = self.fork(body=message('user', 'request ✅') + message('assistant', 'first reply'))
        child = self.fork(parent)
        parent.write_text(parent.read_text() + message('assistant', 'private later turn'))
        start = child.stat().st_size
        child.write_text(child.read_text() + message('assistant', 'new reply'))
        leaf = self.fork(child)
        for path in (child, leaf):
            full = B.transcript(str(path))
            self.assertIn('request ✅', full)
            self.assertIn('first reply', full)
            self.assertNotIn('private later turn', full)
            self.assertEqual(B.last_turn(str(path)), ('request ✅', 'new reply'))
        self.assertEqual(B.transcript(str(child), start), 'A: new reply')

    def test_fail_closed_on_bad_references(self):
        parent = self.fork(body=message('user', 'restricted'))
        self.assertFalse(B.transcript(str(self.fork(parent, cwd='/other'))))
        for key, value in [('thread_id', '../../outside'), ('end_byte_offset', 9999999),
                           ('end_ordinal_exclusive', 1), ('end_byte_offset', -1)]:
            child = self.fork(parent)
            meta = json.loads(child.read_text())['payload']
            meta['history_base'][key] = value
            child.write_text(line('session_meta', **meta))
            self.assertFalse(B.transcript(str(child)))
        child = self.fork(parent)
        target = parent.rename(self.root / 'elsewhere')
        parent.symlink_to(target)
        self.assertFalse(B.transcript(str(child)))

    def test_legacy_empty_summary_ignored_and_replaced(self):
        child = self.fork(self.fork(body=message('user', 'real content')))
        B.save_json(str(Path(B.AUTO) / (child.name + '.json')), {'title': 'Untitled', 'size': child.stat().st_size})
        self.assertIsNone(B.cached_summary(str(child)))
        with patch.object(B, 'current_summarizer', return_value='fake'), \
             patch.object(B, 'llm', return_value='{"title":"Recovered"}') as llm:
            self.assertEqual(B.summarize(str(child))['title'], 'Recovered')
            self.assertIn('real content', llm.call_args.args[1])

    def test_empty_history_never_reaches_model(self):
        with patch.object(B, 'llm') as llm:
            child = self.fork()
            self.assertTrue(B.summarize(str(child))['empty'])
            llm.assert_not_called()

    def test_first_message_does_not_wait_for_the_empty_cache_to_expire(self):
        child = self.fork()
        with patch.object(B, 'current_summarizer', return_value='fake'), \
             patch.object(B, 'llm', return_value='{"title":"Ready"}') as llm:
            B.summarize(str(child))
            child.write_text(child.read_text() + message('user', 'hello'))
            self.assertEqual(B.summarize(str(child))['title'], 'Ready')
            llm.assert_called_once()

    def test_child_without_parent_still_has_its_own_turn(self):
        source = self.fork(body=message('user', 'previous'))
        child = self.fork(source, message('user', 'new question'))
        source.unlink()
        self.assertEqual(B.transcript(str(child)).strip(), 'U: new question')
        self.assertEqual(B.last_turn(str(child)), ('new question', ''))
