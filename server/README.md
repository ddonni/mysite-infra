# server/ — 운영 서버의 설정 파일 사본

AWS 운영 서버(EC2)에만 있던 스크립트, systemd 유닛, Nginx 설정을 **서버와 같은 경로 구조로** 옮겨 둔 것이다.
서버를 다시 만들거나 NHN Cloud로 옮길 때 이 파일로 재현한다(`docs/migration-nhn.md` 0단계).

- 가져온 날: 2026-12-23. AWS 서버에서 `cat`으로 읽기만 했다.
- `server/usr/local/bin/x`는 서버의 `/usr/local/bin/x`와 같은 파일이다.
- `/usr/local/bin/mysite-attack-check`는 [monitor/attack_log_check.py](../monitor/attack_log_check.py)와 같은 파일이라 여기에 다시 두지 않는다. 서버 쪽 끝에 빈 줄이 하나 더 있는 것만 다르다(해시로 확인).
- **비밀이 든 파일은 `.example`로 대신한다.** 키 이름만 있고 값은 없다. 실제 값은 서버에서 직접 채운다.
- Nginx 설정의 `# managed by Certbot` 줄은 certbot이 넣은 것이다. 새 서버에서는 이 줄들을 빼고 `server_name`을 바꾼 뒤 certbot을 다시 돌린다.
- 이 사본을 고치면 서버도 같이 고친다(반대도 마찬가지).

## 파일로 두지 않은 설정 (명령으로 재현)

- **swap**: `/swapfile` 1GB. `fallocate -l 1G /swapfile` → `chmod 600` → `mkswap` → `swapon`, `/etc/fstab`에 등록. swappiness는 `etc/sysctl.d/99-swappiness.conf`.
- **ufw**: 기본 정책 incoming deny / outgoing allow, 허용은 `80`, `443`(IPv4·IPv6). 지금은 포트만 적어서 tcp·udp 둘 다 열려 있다 → 새 서버에서는 `80/tcp`, `443/tcp`로 좁힌다.
- **PostgreSQL 18 (PGDG)**: 설치 후 바꾼 설정이 없다(2026-12-23 확인).
  - `pg_settings`에서 기본값이 아닌 항목은 모두 패키지·initdb가 넣은 값이다(TimeZone Asia/Seoul, ssl on + snakeoil 인증서, shared_buffers 128MB 등).
  - `pg_hba.conf`도 패키지 기본값 그대로: 로컬 소켓은 peer, 127.0.0.1·::1은 scram-sha-256.
  - 앱은 `DATABASE_URL`의 `?sslmode=disable`로 SSL을 쓰지 않는다(트러블슈팅 #11).
  - 할 일은 롤 `mysite`(속성 없음)와 DB `mysite`(소유자 `mysite`)를 만드는 것뿐이다.
- **시간대**: `timedatectl set-timezone Asia/Seoul`.
- **sshd**: AWS에서는 `ssh.socket`·`ssh.service`를 끄고 SSM만 썼다. NHN에서는 SSH를 쓰므로 이 부분은 따르지 않는다(`docs/migration-nhn.md` 3-1).
