# server/ — 운영 서버의 설정 파일 사본

AWS 운영 서버(EC2)에만 있던 스크립트, systemd 유닛, Nginx 설정을 **서버와 같은 경로 구조로** 옮겨 둔 것이다.
서버를 다시 만들거나 NHN Cloud로 옮길 때 이 파일로 재현한다(`docs/migration-nhn.md` 0단계).

- 가져온 날: 2026-12-23. AWS 서버에서 `cat`으로 읽기만 했다.
- `server/usr/local/bin/x`는 서버의 `/usr/local/bin/x`와 같은 파일이다.
- `/usr/local/bin/mysite-attack-check`는 [monitor/attack_log_check.py](../monitor/attack_log_check.py)와 같은 파일이라 여기에 다시 두지 않는다. 서버 쪽 끝에 빈 줄이 하나 더 있는 것만 다르다(해시로 확인).
- **비밀이 든 파일은 `.example`로 대신한다.** 키 이름만 있고 값은 없다. 실제 값은 서버에서 직접 채운다.
- Nginx 설정의 `# managed by Certbot` 줄은 certbot이 넣은 것이다. 새 서버에서는 이 줄들을 빼고 `server_name`을 바꾼 뒤 certbot을 다시 돌린다.
- 이 사본을 고치면 서버도 같이 고친다(반대도 마찬가지).

## 아직 여기 없는 서버 설정

- `/etc/systemd/journald.conf.d/size.conf` (SystemMaxUse=200M)
- `/etc/sysctl.d/99-swappiness.conf`, `/swapfile`
- `/etc/apt/apt.conf.d/52unattended-upgrades-local` (04:00 자동 재부팅)
- ufw 규칙, PostgreSQL 설정(기본값에서 바꾼 것이 있는지)
