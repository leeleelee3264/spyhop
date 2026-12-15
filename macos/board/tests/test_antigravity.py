# AI-GENERATED
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board as B


class AntigravityTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for p in (patch.object(B, 'ANTIGRAVITY_LINKS', str(self.root / 'links')),
                  patch.object(B, '_PROC_CACHE', {'at': 0, 'data': None}),
                  patch.object(B, 'registered_sessions', return_value={}),
                  patch.object(B, 'load_overrides', return_value={})):
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def entry(kind, content=None, status='DONE', second=0, **extras):
        return json.dumps(dict(type=kind, content=content, status=status,
                               created_at='2026-12-15T00:00:%02dZ' % second, **extras)) + '\n'

    def session(self, number):
        sid = '12345678-1234-4abc-89ab-%012d' % number
        brain = self.root / 'antigravity-cli' / 'brain' / sid
        log = brain / '.system_generated' / 'logs' / 'transcript.jsonl'
        log.parent.mkdir(parents=True)
        log.write_text(self.entry('USER_INPUT', 'request %d' % number))
        return brain, log

    def processes(self, rows, open_dirs):
        def lsof(pids, flags):
            if flags:
                return ''
            return ''.join('p%d\n%s' % (pid, ''.join('n%s\n' % path for path in open_dirs.get(pid, ()))) for pid in pids)

        with patch.object(B, '_agent_rows', return_value=rows), patch.object(B, '_lsof', side_effect=lsof), \
                patch.object(B.subprocess, 'run', return_value=SimpleNamespace(stdout='')):
            return B.agent_procs()

    def test_live_cards_have_distinct_transcripts_and_resume_ids(self):
        first, log = self.session(11)
        second, _ = self.session(12)
        log.write_text(log.read_text() + self.entry('PLANNER_RESPONSE', 'one answer', model='gemini-pro', second=1))
        procs = self.processes([(11, 1, 'ttys001', 100, '/bin/agy'), (12, 1, 'ttys002', 100, '/bin/agy')],
                               {11: [first, first], 12: [second]})
        for pid, status, brain, expected_model in ((11, 'wait', first, 'gemini-pro'), (12, 'busy', second, '')):
            a = procs[pid]
            t = {'handle': 'proc_%d' % pid, 'title': 'agy', 'paneKey': 'proc:%d' % pid,
                 'worktreeId': 'one', '_pkind': a['kind'], '_proc': a, 'log': a['log'],
                 'subs': [{'handle': 'helper', 'paneKey': 'helper', 'title': 'Check', 'agent': {'state': 'done', 'agentType': 'codex'}}]}
            _, card, _ = B.render(t, {}, 'one')
            info = t['_info']
            self.assertEqual((info['title'], info['kind'], info['status'], info['sid'], info['resume'], info['model']),
                             ('request %d' % pid, 'antigravity', status, brain.name, 'agy --conversation ' + brain.name, expected_model))
            self.assertIn('Antigravity', card)
        self.assertEqual({Path(a['log']).name for a in procs.values()}, {first.name + '.jsonl', second.name + '.jsonl'})
        self.assertEqual(B.last_turn(procs[11]['log']), ('request 11', 'one answer'))
        self.assertEqual(B.last_turn(procs[12]['log']), ('request 12', ''))

    def test_worker_and_ambiguous_or_headless_processes_do_not_appear(self):
        first, _ = self.session(11)
        second, _ = self.session(12)
        procs = self.processes([(10, 1, 'ttys001', 100, 'omp'), (11, 10, 'ttys001', 101, 'agy'),
                                (12, 1, 'ttys002', 100, 'agy'), (13, 1, '??', 100, 'agy'),
                                (14, 1, 'ttys004', 100, 'agy')],
                               {11: [first], 12: [first, second], 13: [first], 14: [first]})
        self.assertEqual(set(procs), {14})
        self.assertEqual(Path(procs[14]['log']).name, first.name + '.jsonl')

    def test_tool_work_wait_reply_and_interrupt_follow_complete_turns(self):
        brain, real = self.session(11)
        log = B.session_log_link(str(real), B.ANTIGRAVITY_LINKS, brain.name)

        def append(entry):
            with real.open('a') as f:
                f.write(entry)

        def status():
            return B.status_of({'title': 'agy', '_proc': {'kind': 'antigravity', 'busy': B.antigravity_tail(log)[-1]}})

        append(self.entry('PLANNER_RESPONSE', 'checking', tool_calls=[{'name': 'read'}], thinking='hidden reasoning'))
        append(self.entry('GENERIC', 'raw tool result'))
        self.assertEqual(status(), 'busy')
        start = real.stat().st_size
        append(self.entry('PLANNER_RESPONSE', 'final answer', second=3, model='gemini-flash'))
        self.assertEqual(status(), 'wait')
        self.assertEqual(B.transcript(log, start), 'A: final answer')
        self.assertNotIn('raw tool result', B.transcript(log))
        self.assertNotIn('hidden reasoning', B.transcript(log))
        midnight = datetime(2026, 12, 15, tzinfo=timezone.utc).timestamp()
        self.assertEqual(B.turn_times(log), (midnight + 3, midnight))
        append(self.entry('USER_INPUT', 'try again'))
        self.assertEqual(status(), 'busy')
        append(self.entry('GENERIC', status='CANCELED'))
        self.assertEqual(status(), 'wait')
