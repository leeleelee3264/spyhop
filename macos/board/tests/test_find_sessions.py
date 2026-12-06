"""세션 찾기 회귀 시험. 외부 모델과 실제 세션은 사용하지 않는다."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import board as B

SESSIONS = [
    {'handle': 'term_a', 'ws': 'infra', 'status': 'wait', 'title': '입사자 자동화 봇 카드 개선',
     'summary': '입사자 온보딩 슬랙 봇의 진행 카드를 고치는 중',
     'steps': [{'label': '카드 단계 정리', 'state': 'done', 'detail': '온보딩 단계 표시를 바꿨다'}]},
    {'handle': 'term_b', 'ws': 'infra', 'status': 'busy', 'title': 'WAF 차단 룰 점검',
     'summary': '방화벽 룰 순서를 확인하는 중', 'steps': []},
    {'handle': 'proc_42', 'ws': 'home · WezTerm', 'status': 'wait', 'title': 'Spyhop 보드 기여',
     'summary': '보드에 세션 찾기를 붙이는 중', 'todo': [{'label': 'PR 올리기', 'state': 'open'}]},
]


class FindSessionsTest(unittest.TestCase):
    def setUp(self):
        self.saved = dict(vars(B))
        self.tmp = tempfile.TemporaryDirectory(prefix='spyhop-find-')
        B.STATE = str(Path(self.tmp.name) / 'state.json')
        B.save_json(B.STATE, {'sessions': SESSIONS})

    def tearDown(self):
        vars(B).update(self.saved)
        self.tmp.cleanup()

    def test_model_picks_sessions_from_board_summaries(self):
        with patch.object(B, 'llm', return_value='{"matches":[{"id":"s1","why":"입사자 봇 카드를 다룬다"}]} 끝') as model:
            res = B.find_sessions('입사자 자동화 봇 관련된 세션은 뭐야?')
        self.assertEqual(res['by'], 'ai')
        self.assertEqual([m['handle'] for m in res['matches']], ['term_a'])
        self.assertEqual(res['matches'][0]['why'], '입사자 봇 카드를 다룬다')
        self.assertEqual(res['matches'][0]['status'], 'wait')
        body = model.call_args[0][1]
        self.assertIn('입사자 자동화 봇 관련된 세션은 뭐야?', body)
        self.assertIn('온보딩 단계 표시를 바꿨다', body)  # 단계 내용까지 근거로 넘긴다
        self.assertIn('PR 올리기', body)  # 맡긴 일도 넘긴다

    def test_unknown_and_duplicate_ids_are_dropped(self):
        out = '{"matches":[{"id":"s9","why":"x"},{"id":"s1","why":"a"},{"id":"s1","why":"b"},"s3"]}'
        with patch.object(B, 'llm', return_value=out):
            res = B.find_sessions('방화벽')
        self.assertEqual([m['handle'] for m in res['matches']], ['term_b'])

    def test_model_says_nothing_matches(self):
        with patch.object(B, 'llm', return_value='{"matches":[]}'):
            res = B.find_sessions('결제 정산')
        self.assertEqual(res, {'matches': [], 'by': 'ai'})

    def test_falls_back_to_word_overlap_when_model_fails(self):
        with patch.object(B, 'llm', side_effect=RuntimeError('no key')):
            res = B.find_sessions('WAF 룰')
        self.assertEqual(res['by'], 'words')
        self.assertEqual(res['matches'][0]['handle'], 'term_b')
        self.assertEqual(res['matches'][0]['why'], '')

    def test_empty_query_or_board_does_not_call_model(self):
        with patch.object(B, 'llm') as model:
            self.assertEqual(B.find_sessions('   ')['matches'], [])
            self.assertEqual(B.find_sessions('봇', sessions=[])['matches'], [])
        model.assert_not_called()

    def test_many_sessions_send_closest_ones_first(self):
        many = [{'handle': 'h%d' % i, 'title': '무관한 작업 %d' % i} for i in range(B.FIND_MAX + 5)] + [SESSIONS[0]]
        with patch.object(B, 'llm', return_value='{"matches":[]}') as model:
            B.find_sessions('입사자 자동화 봇', sessions=many)
        body = model.call_args[0][1]
        self.assertIn('입사자 자동화 봇 카드 개선', body)
        self.assertEqual(body.count('\n') - 2, B.FIND_MAX)

    def test_board_page_has_finder_outside_redrawn_parts(self):
        head = B.FINDER
        self.assertIn('id="fq"', head)
        self.assertNotIn('class="tiles"', head)  # 갱신 때 .tiles 를 통째로 바꿔도 입력이 남는다
        self.assertIn('function findGo()', B.TEMPLATE)
        self.assertIn('/find?k=__TOKEN__', B.TEMPLATE)


if __name__ == '__main__':
    unittest.main()
