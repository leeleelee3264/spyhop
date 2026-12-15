# AI-GENERATED
"""Gemini CLI 확장이 Spyhop에 전달하는 값은 로컬 세션 식별 정보와 상태뿐이다."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def publish(event):
    pid = os.getppid()  # 훅이 셸에서 exec되므로 부모가 실제 Gemini 프로세스다.
    root = Path.home() / '.spyhop' / 'gemini'
    path = root / ('%d.json' % pid)
    name = event['hook_event_name']
    sid = event['session_id']
    if name == 'Notification' and event.get('notification_type') != 'ToolPermission':
        return
    if name not in ('SessionStart', 'SessionEnd', 'BeforeAgent', 'AfterAgent',
                    'Notification', 'AfterTool', 'BeforeModel'):
        return
    row = subprocess.check_output(['/bin/ps', '-o', 'tty=,lstart=', '-p', str(pid)],
                                  env={'LC_ALL': 'C'}, text=True, timeout=1).split()
    if not row or row[0] in ('??', '?'):
        return  # 터미널 없는 비대화형 호출은 카드에 넣지 않는다.
    start = time.mktime(time.strptime(' '.join(row[1:]), '%a %b %d %H:%M:%S %Y'))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / 'status.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        update(path, event, pid, start, sid, name)


def update(path, event, pid, start, sid, name):
    try:
        previous = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        previous = {}
    same = isinstance(previous, dict) and previous.get('sid') == sid and previous.get('start') == start
    if name == 'SessionEnd':
        if same:
            path.unlink(missing_ok=True)
        return
    # 초기 프롬프트가 SessionStart 완료 전에 달릴 수 있다. 늦은 시작 신호가 턴 상태를 덮지 않게 한다.
    busy = previous['busy'] if same and name == 'SessionStart' else name in ('BeforeAgent', 'AfterTool', 'BeforeModel')
    log = event.get('transcript_path') or (previous.get('log') if same else None)
    tmp = path.with_suffix('.%d.tmp' % os.getpid())
    try:
        with tmp.open('w', encoding='utf-8') as f:
            json.dump({'pid': pid, 'start': start, 'busy': busy,
                       'sid': sid, 'cwd': event['cwd'], 'log': log}, f)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == '__main__':
    os.umask(0o077)
    try:
        publish(json.load(sys.stdin))
    except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        pass  # 표시가 실패해도 Gemini 작업에는 영향이 없어야 한다.
    print('{}')
