# AI-GENERATED
import json
import runpy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board as B


class GeminiTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.registry = self.root / 'gemini'
        self.registry.mkdir()
        for p in (patch.object(B, 'GEMINI_STATE_DIR', str(self.registry)),
                  patch.object(B, 'omp_sessions', return_value={}),
                  patch.object(B, '_PROC_CACHE', {'at': 0, 'data': None}),
                  patch.object(B, '_lsof', return_value=''),
                  patch.object(B, 'load_overrides', return_value={})):
            p.start()
            self.addCleanup(p.stop)

    def session(self, pid, busy=False):
        sid = '12345678-1234-4abc-89ab-%012d' % pid
        log = str(self.root / ('session-2026-12-15T00-00-%d-12345678.jsonl' % pid))
        rows = [dict(sessionId=sid, projectHash='project', kind='main'),
                dict(type='user', content=[{'text': 'request %d' % pid}], timestamp='2026-12-15T00:00:00Z'),
                dict(type='gemini', content=[{'text': 'reply %d' % pid}], model='gemini-2.5-flash',
                     timestamp='2026-12-15T00:00:01Z')]
        Path(log).write_text(''.join(json.dumps(d) + '\n' for d in rows))
        data = dict(pid=pid, start=100, busy=busy, sid=sid, cwd=str(self.root), log=log)
        (self.registry / ('%s.json' % pid)).write_text(json.dumps(data))
        return data

    def processes(self, rows):
        with patch.object(B, '_agent_rows', return_value=rows), patch.object(
            B.subprocess, 'run', return_value=type('Result', (), {'stdout': ''})()
        ):
            return B.agent_procs()

    def test_two_sessions_in_one_folder_keep_distinct_cards_and_turns(self):
        first, second = self.session(11, True), self.session(12)
        procs = self.processes([(11, 1, 'ttys001', 100, 'node'), (12, 1, 'ttys002', 100, 'node'),
                                (13, 1, 'ttys003', 100, 'node')])
        self.assertEqual(set(procs), {11, 12})
        for data, status in ((first, 'busy'), (second, 'wait')):
            pid = data['pid']
            a = procs[pid]
            t = {'handle': 'proc_%d' % pid, 'title': 'Gemini', 'paneKey': 'proc:%d' % pid,
                 'worktreeId': 'one', '_pkind': a['kind'], '_proc': a, 'log': a['log']}
            B.render(t, {}, 'one')
            info = t['_info']
            self.assertEqual((info['kind'], info['status'], info['sid'], info['resume'], info['model'], info['full']),
                             ('gemini', status, data['sid'], 'gemini --resume ' + data['sid'],
                              'gemini-2.5-flash', 'reply %d' % pid))
            self.assertEqual(info['title'], 'request %d' % pid)
            self.assertIn('U: request %d\nA: reply %d' % (pid, pid), B.transcript(a['log']))

    def test_stale_pid_and_mismatched_transcript_are_not_claimed(self):
        self.session(11)
        second = self.session(12)
        second['sid'] = '00000000-0000-4000-8000-000000000000'
        (self.registry / '12.json').write_text(json.dumps(second))
        procs = self.processes([(11, 1, 'ttys001', 120, 'node'), (12, 1, 'ttys002', 100, 'node')])
        self.assertNotIn(11, procs)
        self.assertNotIn('log', procs[12])

    def test_late_start_preserves_active_turn_and_ignores_end_for_another_session(self):
        update = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'gemini/status.py'))['update']
        path = self.registry / '11.json'
        request = {'cwd': str(self.root), 'transcript_path': 'native.jsonl'}
        update(path, request, 11, 100, 'one', 'BeforeAgent')
        update(path, {'cwd': request['cwd'], 'transcript_path': ''}, 11, 100, 'one', 'SessionStart')
        update(path, request, 11, 100, 'old', 'SessionEnd')
        self.assertTrue(json.loads(path.read_text())['busy'])
        self.assertEqual(json.loads(path.read_text())['log'], request['transcript_path'])
        update(path, request, 11, 100, 'one', 'AfterAgent')
        self.assertFalse(json.loads(path.read_text())['busy'])
        update(path, request, 11, 100, 'one', 'SessionEnd')
        self.assertFalse(path.exists())

    def test_permission_wait_and_return_to_work(self):
        update = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'gemini/status.py'))['update']
        path = self.registry / '11.json'
        request = {'cwd': str(self.root), 'transcript_path': 'native.jsonl'}
        for resume in ('AfterTool', 'BeforeModel'):
            for event, expected in [('BeforeAgent', 'busy'), ('Notification', 'wait'),
                                    (resume, 'busy'), ('AfterAgent', 'wait')]:
                update(path, request, 11, 100, 'one', event)
                proc = {**json.loads(path.read_text()), 'kind': 'gemini'}
                self.assertEqual(B.status_of({'title': '', '_proc': proc}), expected)

    def test_summary_increment_reads_new_visible_content_not_thoughts_or_tools(self):
        data = self.session(11)
        log = data['log']
        offset = B.line_end(log)
        with open(log, 'a') as f:
            f.write(json.dumps(dict(type='gemini', content=[{'text': 'private thought', 'thought': True},
                                                            {'text': 'completed answer'}],
                                    toolCalls=[{'result': 'private tool output'}])) + '\n')
            f.write('{"type":"gemini"')
        self.assertEqual(B.transcript(log, offset), 'A: completed answer')
        self.assertEqual(B.last_turn(log), ('request 11', 'completed answer'))
