#!/usr/bin/env python3
"""공격으로 보이는 요청이 2xx나 500을 받았으면 exit 1 → systemd OnFailure= → 디스코드.

404로 끝난 공격 시도는 알리지 않는다(접근 로그에는 남는다).
10분마다 실행되어 바로 앞의 10분 구간(예: 14:10에 실행 → 14:00~14:09)만 본다.
"""
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote, unquote_plus

LOG = os.environ.get("ACCESS_LOG", "/var/log/nginx/access.log")
SLOT = 600  # 초. 타이머 간격과 같아야 빠지거나 겹치는 구간이 없다

# 앞의 규칙은 Nginx 차단 규칙과 같다. 바꾸면 둘 다 바꾼다
PATH = re.compile(
    r"\.php(/|$)|/\.(?!well-known/)"
    r"|(credentials?|service-account|gcp-sa|firebase-adminsdk)\.json$", re.I)
QUERY = {
    "sql": re.compile(r"'\s*(or|and)\s+[^=\s]+\s*=|\bunion\b.*\bselect\b"
                      r"|;\s*(drop|delete|insert|update)\b", re.I),
    "script": re.compile(r"<\s*script\b", re.I),
    "traversal": re.compile(r"\.\.[\/]"),
}
LINE = re.compile(r'\S+ \S+ \S+ \[([^\]]+)\] "(\S+) (\S+) [^"]*" (\d{3})')


def classify(target):
    path, _, query = target.partition("?")
    if PATH.search(unquote(path)):
        return "path"
    query = unquote_plus(query)
    return next((name for name, rule in QUERY.items() if rule.search(query)), None)


def read_lines():
    # 자정에 로그 파일이 바뀌면 앞 구간이 .1에 있을 수 있다
    for name in (LOG + ".1", LOG):
        if name != LOG and not os.path.exists(name):
            continue
        with open(name, encoding="utf-8", errors="replace") as f:
            yield from f


def main():
    now = int(datetime.now(timezone.utc).timestamp())
    end = datetime.fromtimestamp(now - now % SLOT, timezone.utc)
    start = end - timedelta(seconds=SLOT)
    attempts = danger = 0
    for line in read_lines():
        m = LINE.match(line)
        if not m:
            continue
        when, method, target, status = m.groups()
        if not start <= datetime.strptime(when, "%d/%b/%Y:%H:%M:%S %z") < end:
            continue
        kind = classify(target)
        if not kind:
            continue
        attempts += 1
        if status[0] == "2" or status == "500":
            danger += 1
            # ? 뒤의 내용은 사용자 입력일 수 있어 남기지 않는다
            print(f"경고: {kind} {status} {method} {ascii(target.partition('?')[0][:120])}")
    print(f"{start.astimezone():%m-%d %H:%M}부터 10분: 공격 시도 {attempts}건, 위험 {danger}건")
    return 1 if danger else 0


if __name__ == "__main__":
    sys.exit(main())
