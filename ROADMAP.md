# mysite 이사 프로젝트 — Render에서 내가 운영하는 서버로

> 목표: mysite-backend(FastAPI + PostgreSQL + WebSocket)를 Render 무료 플랜에서 AWS의 내 리눅스 서버로 옮기고, **직접 운영**한다.
> 1단계는 지금 지원 가능한 SE 공고(리눅스·WEB/WAS·DB·네트워크·장애 처리)를, 2~3단계는 데브옵스 공고(IaC·CI/CD·관측성·쿠버네티스)를 겨냥한다.

## 진행 규칙

- 코드와 설정은 **내가 직접** 짠다. Claude는 힌트·개념 설명·리뷰 담당. 막히면 에러 원문을 들고 물어본다.
- 각 단계는 **완료 확인** 항목을 내 눈으로 확인해야 체크한다.
- 문제가 생기면 `TROUBLESHOOTING.md`에 바로 적는다: **증상 → 원인 추측 → 확인한 것 → 진짜 원인 → 해결 → 배운 점.** 이게 면접에서 제일 강한 무기다.
- 단계 하나 끝날 때마다 커밋.

공고 표시: 🅢 = 위즈코리아 SE(지금 지원 가능) · 🅓 = 데이터유니버스 클라우드 인프라(목표)

---

## 1단계 — 리눅스 서버 한 대에 직접 올리기

### 1-0. 이사 전 측정 (학원에서도 가능)

- [X] Render 백엔드가 **잠든 상태**(15분 이상 요청 없음)에서 첫 응답 시간 측정 — 3번
- [X] 깨어 있는 상태의 응답 시간 측정 — 10번 평균
- [X] 현재 DB 크기, 테이블 목록, 환경변수 목록(값 말고 이름만) 정리

- 힌트: PowerShell에서 `curl.exe -s -o NUL -w "%{time_total}\n" <백엔드 주소>`
- 완료 확인: 숫자가 `MEASUREMENTS.md`에 적혀 있다 → 마지막에 이사 후 숫자와 비교
- 공고: 🅓 성능 지표 분석

### 1-1. 계정 안전장치

- [X] 루트 계정 MFA, 작업용 IAM 사용자(+MFA) 만들고 앞으로 콘솔은 IAM 사용자로만
- [X] 예산 알림 확인 (이미 생성함 ✅)
- [X] 학원 PC에는 액세스 키 저장 금지 — 콘솔 로그인만 하고 끝나면 로그아웃

- 권한 선택 근거는 `README.md` "선택 근거"에 기록
- 공고: 🅢 보안 / 🅓 운영

### 1-2. 네트워크를 손으로 만들기 (콘솔)

- [X] VPC, 퍼블릭 서브넷, 인터넷 게이트웨이, 라우팅 테이블을 **기본 VPC 말고 직접** 만든다
- [X] 보안그룹: 80/443은 전체, 22(SSH)는 **내 IP만** — 또는 SSM Session Manager로 22번 자체를 닫기 → **SSM 선택, 22번 닫음** (1-3에서 EC2에 SSM용 IAM 역할 필요)

- 선택 근거는 `README.md` "선택 근거 > 네트워크"에 기록
- 생각할 것: 서브넷의 "퍼블릭"은 무엇으로 결정되나? (라우팅 테이블 한 줄)
- 비용 주의: NAT 게이트웨이는 만들지 않는다 (켜두기만 해도 월 수만 원)
- 완료 확인: 내가 만든 VPC 구성을 종이에 그려서 설명할 수 있다
- 공고: 🅢 NW · 네트워크관리사 / 🅓 네트워크

### 1-3. 서버(EC2) 띄우기

- [X] Ubuntu 24.04 LTS, t4g.small 정도 (작은 서버 + 스왑으로 버틸지 직접 판단) → **`t4g.micro` + 스왑**, 키 페어 없이 SSM, IMDSv2만 허용, 디스크 8GB
- [X] 고정 IP(Elastic IP) 연결 → **1-8(도메인) 직전으로 미룸** (그전까지는 작업할 때만 켜서 비용 절감) → 2026-10-18 1-8에서 할당·연결

- 완료 확인: 내 PC에서 서버에 접속된다
- 비용 메모: 서버 + 고정 IP + 디스크 대략 월 2만 원 안팎 — 실제 청구액을 `MEASUREMENTS.md`에 기록

### 1-4. 리눅스 기본 보안·운영 세팅

- [X] 작업용 사용자 + sudo, SSH 비밀번호 로그인·root 로그인 끄기 → SSM의 `ssm-user`가 작업용 사용자 역할, **sshd 자체를 끔**(`ssh.socket`·`ssh.service` disable)
- [X] 방화벽(ufw) — 보안그룹과 이중으로 두는 이유를 설명할 수 있게
- [X] 자동 보안 업데이트(unattended-upgrades), 시간대 Asia/Seoul → 자동 재부팅 04:00 KST 추가
- [X] 메모리가 작으면 스왑 파일 → `/swapfile` 1GB, swappiness 10

- 완료 확인: ~~비밀번호로 SSH 시도 → 거절되는 걸 직접 본다~~ → SSH를 안 쓰므로 **재부팅 후에도 22번을 듣는 프로세스가 없다**(`ss -tlnp`)로 변경. 2026-10-08 확인
- 공고: 🅢 리눅스·OS, 취약점 조치 · 리눅스마스터

### 1-5. PostgreSQL 직접 운영 (DB)

- [X] 설치, 앱 전용 DB 사용자/DB 생성 (슈퍼유저로 앱 돌리지 않기) → PGDG 저장소에서 **PostgreSQL 18**, 롤 `mysite`(속성 없음) + DB `mysite`(소유자 `mysite`)
- [X] 외부 접속 차단 — 서버 안에서만 접속되게 (`listen_addresses`, `pg_hba.conf`) → 기본값 `localhost`·`127.0.0.1:5432` 확인. 학원에서 외부 접속 실패 확인(학원 방화벽일 수도 있어서 집에서 재확인)
- [X] Neon에서 `pg_dump` → 내 서버에 복원, 행 개수 비교로 데이터 이전 검증 → 2026-10-17 리허설 완료: rooms 26 / pages 26 / records 150 / alembic_version 1, 덤프와 일치, 소유자 전부 `mysite`. 1-9 전환 때 같은 절차로 다시 덤프

- 생각할 것: Neon(관리형)을 버리고 직접 운영하면 무엇을 얻고 무엇을 책임지게 되나?
- 완료 확인: 서버 밖에서 5432 접속 시도 → 실패, 안에서는 성공
- 공고: 🅢 DB / 🅓 RDB

### 1-6. 앱을 리눅스 서비스로 실행 (WAS)

- [X] 코드 배치, Python 가상환경, 의존성 설치, Alembic 마이그레이션 → `/opt/mysite-backend`(root 소유), 앱 실행 계정 `mysite`(nologin). 마이그레이션은 앱 시작 시 자동 (코드가 DB보다 오래돼서 실패 → 트러블슈팅 #8)
- [X] **systemd 서비스**로 uvicorn 실행 — `mysite-backend.service`, `127.0.0.1:8000`, `Restart=always`, `ProtectSystem=strict` 등. 2026-10-17 확인: 재부팅 후 자동 기동, `kill -9` 후 새 PID로 복구, 실행 계정 `mysite`
- [X] 환경변수는 권한 600 파일로 (깃에 절대 안 올림) → `/etc/mysite/backend.env`(root 600, systemd가 읽어서 주입). AWS 키 없음(EC2 역할)
- [X] (추가) S3: 예전 버킷이 다른 계정·시드니라 이 계정 서울에 `mysite-photos-ddonni` 새로 만듦. 역할에 `records/*` PutObject만

- 완료 확인: `sudo reboot` 후 아무것도 안 해도 앱이 떠 있다 / 프로세스를 `kill` 하면 다시 살아난다
- 공고: 🅢 WAS, 리눅스 / 🅓 시스템

### 1-7. Nginx 리버스 프록시 (WEB)

- [X] Nginx가 80/443을 받고 uvicorn으로 넘긴다 (uvicorn은 외부에 직접 안 열기) → 2026-10-18: 80 → `127.0.0.1:8000`, 8000 외부 차단 확인. `X-Forwarded-For $remote_addr`(덮어쓰기), `client_max_body_size 11m`
- [X] **WebSocket 프록시 설정** — `proxy_http_version 1.1` + Upgrade/Connection 헤더(`map`). 핸드셰이크 101, **211초 유지 후 정상 종료**(양쪽 20초 ping으로 Nginx 60초 유휴 타임아웃에 안 걸림). 조사하다 앱 쪽 문제 둘 발견·수정: 로그가 꺼져 있음(트러블슈팅 #9), PostgreSQL 재시작 후 첫 요청 500(#10)

- 완료 확인: 브라우저 개발자도구에서 WebSocket 연결이 101로 열리고 몇 분 놔둬도 유지된다
- 공고: 🅢 WEB/WAS

### 1-8. 도메인과 HTTPS

- [X] 도메인 결정 (구매 vs 무료 서브도메인) → DNS A 레코드 → 2026-10-18: Elastic IP 할당·연결 + DuckDNS `mysite-ddonni.duckdns.org`
- [X] Let's Encrypt 인증서 + **자동 갱신이 실제로 예약돼 있는지** 확인 → `certbot --nginx --redirect`, ECDSA, 만료 2027-01-16. `certbot.timer` 예약 + `renew --dry-run` 성공. HTTP→HTTPS 301, `https://.../health` 200, `wss://` 210초 유지

- 생각할 것: 프런트(GitHub Pages)가 HTTPS인데 백엔드가 HTTP면 브라우저는 왜 막나?
- 완료 확인: `https://내도메인`으로 API 응답, 인증서 만료일 확인
- 공고: 🅢 NW / 🅓 네트워크

### 1-9. 프런트 연결과 전환 (롤백 계획 먼저)

- [X] **롤백 계획을 먼저 적는다**: 문제가 생기면 무엇을 바꿔서 Render로 되돌리나 → `CUTOVER.md` (롤백 스위치 = `config.js` 한 줄을 revert, 롤백 B = EC2 → Neon 역방향 덤프)
- [X] `js/shared/config.js`의 API 주소 변경, CORS 확인 → 2026-10-18 21:21 전환 (`mysite` `53fb4ff`), 브라우저 체크리스트 통과
- [X] 며칠 병행 운영 → 문제 없으면 Render 정리 → 2026-10-25: 일주일 병행 + 콜드 스타트 10회 측정 후 Render 서비스·Neon 프로젝트 삭제. 롤백 A/B는 이제 불가(서버 재구축 + S3 백업 복원으로 대체)
- [X] (후보) S3 버킷을 시드니 → 서울로 옮기기 — 새 버킷 → 2026-10-17 1-6에서 이 계정 서울에 `mysite-photos-ddonni` 생성, 전환 후 새 업로드는 여기로
- [X] 예전 사진(시드니, 다른 계정 버킷) 새 버킷으로 복사 + DB의 `photo_url` 갱신 → 2026-10-25: 149장 복사(fail 0), `UPDATE 149`, 151개 전부 200. 로비에서 안 보이던 문제(CORS + 브라우저 캐시)는 트러블슈팅 #13 — **진단은 내가 이끎**

- 완료 확인: 실제 사이트에서 그림 저장·동기화·라이브러리 사진 업로드가 다 된다
- 공고: 🅢 구축·운영 / 🅓 서비스 안정성

### 1-10. 백업과 복구 훈련

- [X] 매일 `pg_dump` → S3 업로드 (systemd timer 또는 cron), 오래된 백업 자동 삭제 → 2026-10-18: `mysite-db-backup.timer`(03:30) + `.service`(User=postgres, peer 인증이라 비밀번호 파일 없음) + `/usr/local/bin/mysite-db-backup`. 비공개 버킷 `mysite-backups-ddonni`, 수명 주기 14일. 역할은 `db/*` Put/Get만(삭제 권한 없음)
- [X] **복구 훈련**: 새 DB에 백업을 복원해서 데이터 확인, 걸린 시간 측정 → 0.823초, 행 수 일치. RPO 24시간 / RTO는 MEASUREMENTS 2-2b
- [X] (남은 것) 타이머가 실제로 새벽에 돌았는지 다음 날 확인 → 2026-10-19 03:30:50 무인 실행 성공, S3 파일 확인(MEASUREMENTS 2-2c). 백업 실패 알림은 2단계(관측성)로 넘김

- 완료 확인: "어제 백업에서 몇 분 안에 복구 가능"을 숫자로 말할 수 있다
- 공고: 🅢 DB, 장애 처리

### 1-11. 일부러 고장 내기 (장애 대응 연습)

- [X] 앱 프로세스 강제 종료 → 자동 복구되는지 → 1-6에서 확인(`kill -9` 후 3초 안에 새 PID, 2026-10-17)
- [X] PostgreSQL 중지 → 사이트는 어떻게 보이고, 로그(`journalctl`, Nginx error log)엔 뭐가 남나 → 2026-10-19 트러블슈팅 #11: 예측 4개 적중, `/health`는 거짓 healthy(readiness 체크 필요), ProtectHome 때문에 SSL 시도가 매번 실패하던 문제 발견 → `sslmode=disable`
- [X] 디스크·메모리 부족 상황 확인 방법 익히기 (`df`, `free`, `top`) → `df -h`, `free -h`(available을 볼 것), `ps -eo rss,... --sort=-rss`로 범인 찾기(10/17 unattended-upgrades 119MB)
- [X] 8GB 디스크를 일부러 가득 채워 보고 → 서버를 켠 채로 EBS 볼륨 확장 (1-3에서 일부러 8GB로 둠) → 2026-10-19 트러블슈팅 #12: 100%에서 읽기 ○, 그림 저장 500(**Nginx** 본문 임시 파일 실패), 파일 삭제로 저절로 회복. 볼륨 확장은 되돌릴 수 없어서 **방법만 정리**(#12 아래)
- [X] 로그가 디스크를 채우지 않게 로그 로테이션 확인 → 2026-10-19: Nginx는 logrotate 매일 00:00·14개·압축(실제로 돈 것 확인). journald는 기본 상한이 디스크의 10%(≈680MB)라 `/etc/systemd/journald.conf.d/size.conf`로 **SystemMaxUse=200M**(현재 94MB, 하루 약 8MB → 약 25일 보관)

- 완료 확인: 각 실험이 `TROUBLESHOOTING.md`에 기록돼 있다
- 공고: 🅢 장애 처리·트러블슈팅 / 🅓 서비스 안정성

### 1-12. 마무리 문서화

- [X] 이사 후 응답 시간 재측정 → 1-0 숫자와 비교 → MEASUREMENTS 2-2a, 2-3 (속도는 원인 분석 확인용으로만, 운영 지표 표를 따로 둠)
- [X] README: 구성도, 선택 근거, 월 비용, 롤백·복구 방법 → 2026-10-19 초안(한눈에 보기, mermaid 구성도, 1-6~1-11 선택 근거, 비용, 롤백·복구 표)
- [ ] 완료 확인: 처음 보는 사람이 README만 보고 구조를 이해한다 → **사용자 검토 + GitHub에서 mermaid 렌더링 확인 필요**

---

## 2단계 — 자동화와 관측성 (요약)

- 1단계에서 **손으로 만든 걸 Terraform으로 코드화** (VPC, 보안그룹, EC2) — 손으로 해봤기 때문에 코드가 읽힌다
- GitHub Actions로 배포 자동화 (골드버그 때 만든 GitHub OIDC·최소 권한 IAM 재사용)
- Prometheus + node_exporter + Grafana, 장애 알림
- 공고: 🅓 IaC, CI/CD, Observability

### 1단계에서 직접 겪고 넘긴 할 일

남이 정해 준 목록이 아니라 운영하고 실험하면서 나온 것들이다. 괄호 안이 출처다.

**관측성 — 지금은 문제가 생겨도 아무도 모른다**
- [X] **readiness 체크** → 2026-10-27: `/health`(liveness, 프로세스만)와 `/health/db`(readiness, `rooms`에서 한 줄 조회)를 나눔. DB가 안 되면 503 + 이유는 서버 로그에만, 접속·쿼리 각각 3초 넘으면 포기 (백엔드 `9ba1705`, 트러블슈팅 #11)
  - 나눈 이유: liveness에 DB까지 넣으면, DB가 죽었을 때 프로세스를 재시작하게 된다. 재시작해도 죽은 DB는 살아나지 않는다. 그래서 "서비스를 쓸 수 있는 상태인가"(readiness)는 따로 둔다. 또 `/health`는 응답 시간 측정의 기준선이라(MEASUREMENTS) 그대로 둬야 이전 숫자와 비교할 수 있다
- [X] **디스크 사용률 알림** → 2026-10-28: 10분마다 검사, 루트(/) 80% 이상이면 디스코드 알림. 100%가 되면 장애 순간의 로그부터 사라지기 때문에 그 전에 알아야 한다 (#12)
  - 구성: `mysite-resource-check.timer`(`OnCalendar=*:0/10`) → `.service`(`DynamicUser=yes`, `OnFailure=notify-failure@%n.service`) → `/usr/local/bin/mysite-resource-check`. 기준을 넘으면 숫자를 로그에 찍고 `exit 1` → 백업 알림과 같은 경로로 디스코드
  - 매번 현재 값을 로그에 남김 → `journalctl -u mysite-resource-check`로 추세를 볼 수 있다
  - 시험: 기준을 1%로 낮춘 임시 서비스(`systemd-run -E DISK_MAX=1 ...`)로 알림 도착 확인
- [X] **백업 실패 알림** → 2026-10-27~28: 백업 서비스가 실패하면 systemd `OnFailure=`가 알림 서비스를 실행 → 디스코드 웹훅 (1-10)
  - 구성: `mysite-db-backup.service`에 drop-in `OnFailure=notify-failure@%n.service` → 템플릿 유닛 `notify-failure@.service`(`DynamicUser=yes`) → `/usr/local/bin/mysite-notify`(curl `--fail`, 60초 제한). 웹훅 URL은 `/etc/mysite/alert.env`(root 600)에만
  - 시험: 무조건 실패하는 임시 서비스(`systemd-run ... /bin/false`)로 알림 도착 확인. 진짜 백업은 건드리지 않음
  - 백업 스크립트가 `set -euo pipefail` + 임시 파일 방식이라, 덤프·업로드 어느 쪽이 실패해도 서비스가 "실패"로 끝난다(그래야 `OnFailure=`가 동작)
  - **이걸로 못 잡는 것**: ① 타이머가 꺼져서 백업이 **아예 안 돎**(실패가 아니라 실행이 없음 → 정해진 시간에 성공 신호가 안 오면 알리는 방식이 필요) ② **서버가 통째로 죽음**(서버 안에서는 알림을 못 보냄 → 아래 바깥 확인)
- [X] **바깥에서 서버 확인** → 2026-10-28: 도쿄 리전(ap-northeast-1) Lambda `mysite-health-monitor`가 5분마다(EventBridge `rate(5 minutes)`) `/health/db`를 찔러 보고, 실패하면 디스코드로 알림. 코드는 [monitor/lambda_function.py](monitor/lambda_function.py)
  - 서버와 다른 리전에 둔 이유: 서울 리전에 문제가 생겨도 감시자는 살아 있게. (계정 자체가 멈추면 둘 다 멈추는 건 감수)
  - 시험: `HEALTH_URL`을 없는 경로로 바꿔 실행 → 404 세 번 → 알림 도착. 실행 시간 41.5초(쉼 40초 + 요청 3번 약 1초 + 디스코드 0.6초), 메모리 51MB/128MB. 정상일 때는 요청 한 번으로 1초 안에 끝남
  - 제한 시간 2분: 최악은 서버가 응답하지 않을 때 20초 대기 × 3 + 쉼 20초 × 2 = 100초
  - 정한 것: 한 번 실행할 때 **20초 간격으로 3번** 찔러서 3번 다 실패해야 알림(약 40초 이상 장애). 새벽 자동 재부팅(약 19초, MEASUREMENTS 2-2c)이나 배포 중 502(#14)에는 울리지 않게. 실행마다 기억이 없어도 되는 방식이라 실패 횟수를 따로 저장하지 않는다
  - 복구 알림은 받지 않는다. 대신 장애가 이어지는 동안 5분마다 알림이 오고, 저절로 복구됐는지는 직접 확인해야 한다
- [X] **메모리 감시** → 2026-10-28: 같은 검사에서 `MemAvailable`이 150MB 미만이면 알림. 1GB 서버라 자동 업데이트(약 119MB)와 앱이 겹치는 순간이 가장 위험하다 (1-6 측정, 평소 available 약 480~520Mi)
  - `free`가 아니라 `available`을 본다: 리눅스는 남는 메모리를 캐시로 써서 `free`는 평소에도 작다
  - **한계**: 10분에 한 번 재는 방식이라 순간적인 피크는 놓칠 수 있다 → (검토) OOM killer 발생을 감지해 알림
- [ ] 알림이 생기기 전까지는 사람이 대신 확인한다: 이틀에 한 번 `backup ok` 개수, `df -h /`, `/api/rooms/TTHB8N` 200 → 10/28 기준 디스크·서버 생존은 알림으로 대체됨. 남은 건 **백업이 아예 안 돌았는지**(`backup ok` 개수) → (검토) 정해진 시간에 성공 신호가 안 오면 알리는 방식(dead man's switch)
- [ ] (검토) SSM 세션 로깅(S3/CloudWatch): bash 기록은 세션을 끝낸 방식에 따라 남지 않아서 감사 기록이 될 수 없다 (#6)

**IaC — 서버를 통째로 잃으면 지금은 수 시간 걸린다**
- [X] **운영 중인 인프라를 Terraform으로 import** → 2026-10-29~11-06: 서울 VPC·서브넷·IGW·라우팅·보안 그룹·EC2·Elastic IP + 도쿄 바깥 감시(EventBridge·Lambda·역할·정책·로그 그룹) 17개가 `terraform plan` → **No changes**. 새로 만든 게 아니라 손으로 만든 것을 장부에 등록했고, 서버는 한 번도 재시작되지 않았다. 코드는 [terraform/](terraform/)
  - 실행은 **AWS CloudShell**(콘솔 로그인 권한, PC에 키를 남기지 않음). state는 S3(`use_lockfile`로 잠금, 버전 관리). 이 버킷만 손으로 만들었다(장부를 둘 곳을 Terraform으로 만들 수 없음)
  - 방식: `import` 블록 → `plan -generate-config-out`으로 초안 → 다듬기 → `plan -out` → `apply` → `No changes`. 초안은 안 쓰는 기능(IPv6·IPAM·Outposts)의 빈 값끼리 충돌해서 그대로는 plan도 안 된다. 바꾸면 교체(`-/+`)되는 값(AMI, 서브넷, 디스크 암호화, 보안 그룹 설명)은 지금 값 그대로 적고, AWS가 정하는 값(사설 IP, ENI)은 적지 않았다
  - 운영 서버·EIP·VPC·서브넷·보안 그룹에 `prevent_destroy`. 계정 ID는 `data.aws_caller_identity`로 읽어 공개 레포에 적지 않음
  - Lambda 코드는 콘솔 편집기 대신 `monitor/lambda_function.py`를 `archive_file`로 묶어 배포(코드가 git 한 곳에만). 환경 변수는 웹훅 URL 때문에 `ignore_changes`. 로그 보관 무기한 → 30일
  - 초안을 읽다가 발견: 루트 디스크 **암호화 안 됨**(바꾸려면 디스크 교체), CPU 크레딧 `unlimited`(T4g 기본값, 오래 과부하면 추가 요금)
- [ ] 남은 것: EC2 역할·OIDC 배포 역할, S3 버킷 두 개(사진·백업), 메인 라우팅 테이블·default 보안 그룹
- [ ] **재구축 시간 다시 재기**: 목표는 서버 재구축 RTO를 "수 시간"에서 "수십 분"으로 줄이는 것 (MEASUREMENTS 2-2b). 인프라는 `apply` 한 번이 됐지만, 서버 안 설정은 아직 손으로 해야 한다(아래 줄)
- [ ] (검토) 웹훅 URL을 SSM Parameter Store로 옮기고 Lambda가 읽게 → `ignore_changes` 없애기
- [ ] 서버 안의 설정(Nginx, systemd 유닛, journald, 백업 스크립트)도 재현할 수 있게 → user-data 스크립트나 Ansible 검토

**CI/CD — main에 push하면 테스트 → 배포 (2026-10-28부터)**
- [X] **GitHub Actions → EC2 배포 자동화** → 2026-10-28: 백엔드 `7256542`. GitHub OIDC → IAM 역할 `github-deploy-mysite-backend` → SSM `send-command`로 서버의 `/usr/local/bin/mysite-deploy <SHA>` 실행. GitHub에 AWS 키를 저장하지 않고, 서버에 SSH 포트도 열지 않는다
  - 최소 권한: 신뢰 정책은 이 레포의 `main` 브랜치만(`sub`), 권한은 이 인스턴스 하나에 `AWS-RunShellScript` 문서로 `SendCommand` + 결과 조회(`GetCommandInvocation`)뿐
  - **테스트한 그 커밋만 배포**: `git pull`이 아니라 `fetch` + `checkout --detach <SHA>`. 테스트하는 사이 main에 새 커밋이 들어와도, 테스트를 거치지 않은 코드는 올라가지 않는다. 그래서 서버는 detached HEAD 상태다
  - 서버 스크립트는 SHA를 40자리 16진수로만 받고(명령 주입 방지), `origin/main`에 들어 있는 커밋인지 확인한다(`merge-base --is-ancestor`). `flock`으로 서버에서 배포는 한 번에 하나, 워크플로는 `concurrency`로 차례대로
  - 손으로 배포할 때도 브랜치가 아니라 커밋을 가리킨다: `sudo mysite-deploy $(git -C /opt/mysite-backend ls-remote origin refs/heads/main | cut -f1)`
  - 서버 코드와 DB 마이그레이션은 같은 시점에 바뀐다(마이그레이션이 앱 기동 때 돌아서, #8). 대신 코드만 되돌리면 안 되는 경우가 생긴다 → README "롤백·복구 방법"
  - 첫 실행은 역할을 빌리는 단계에서 실패 → 트러블슈팅 #15 (OIDC `sub`에 ID가 붙어 옴)
- [X] **테스트가 통과해야만 배포** → `deploy` 잡이 `needs: test`, main push에서만 실행(PR은 테스트만). Render 시절에는 CI 결과와 상관없이 push만 하면 배포됐다 (1-0)
- [X] **배포 실패 알림** → 배포 잡의 어느 단계든 실패하면 실행 링크를 디스코드로. 첫 실행 실패(#15) 때 실제로 도착함
- [ ] **배포 중 502**: 배포 뒤 `/health/db`를 20초 간격 3번 확인해서 한 번이라도 200이면 성공으로 넣음(바깥 감시와 같은 규칙). 하지만 `systemctl restart` 하는 몇 초 동안의 502 자체는 그대로다(#14) → 3단계 무중단 배포에서
- [X] ~~CI 이미지 태그 버그~~ → 해당 없음: 운영 서버는 이미지를 쓰지 않아서 `build-image` 잡을 지웠다. 롤백할 버전은 git 커밋(SHA)으로 남는다 (1-0)
- [ ] (검토) 자동 롤백: 지금은 실패를 알리기만 한다. 마이그레이션이 들어간 배포는 코드만 되돌리면 #8처럼 무한 재시작할 수 있어서, 사람이 보고 판단한다

**비밀 값 — 서버 디스크에 평문 비밀이 있었다 (2026-12-01~02)**
- [X] **비밀 값 → SSM Parameter Store** → 2026-12-02: `/mysite/backend/` SecureString 4개(DB 주소, 방 토큰 서명 키, Kakao·TMDB 키). systemd drop-in `ExecStartPre`가 받아 `/run/mysite/`에 쓰고 앱에 넣는다. 앱 코드는 바꾸지 않았다. 구조와 선택 근거는 README
  - 시험: ① 해시 비교로 값 4개 일치(값은 출력하지 않음) ② env 파일에서 4줄 삭제 후 restart 200 + 사이트에서 편집·검색 ③ 재부팅 후 파일 새로 생성 → 스크립트 → 앱 순서 ④ 인라인 정책 Resource를 잠깐 바꿔 AccessDenied, 종료 코드 1, 기존 파일 그대로 → 되돌린 뒤 정상
  - IAM 정책을 바꾼 직후 몇 초는 예전 권한이 그대로 통했다. 권한 변경 직후의 결과는 믿지 말고 조금 뒤 다시 확인한다
  - 도중에 장애: 시험하지 않고 저장해 둔 drop-in을 자동 업데이트의 재시작이 적용 → 3시간 42분 → 트러블슈팅 #16
- [ ] 웹훅 URL도 Parameter Store(`/mysite/alert/`)로 → 서버 알림 스크립트와 Lambda가 읽게, Terraform `ignore_changes` 없애기 (IaC의 (검토) 항목과 같음)

**보안 — 실제 접근 로그를 보고 막을 것을 정했다 (2026-12-07)**
- [X] **공격 탐색 경로 차단** → `.php`, 숨김 파일(`/.well-known/` 제외), 인증 키 파일 이름을 Nginx에서 404. 과거 로그 13,471건으로 먼저 시험: 1,627건이 걸리고 2xx는 0건. 근거는 README
  - 처음 적용할 때 되돌리기 명령까지 실행해서 규칙이 빠졌다. 상태 코드는 똑같이 404였고, 본문이 JSON이라서 알아챘다
- [X] **Nginx 버전 숨기기 + 보안 헤더 3개** → 200과 404 응답 모두에서 확인
- [X] **공격 요청이 2xx나 500을 받으면 알림** → `mysite-attack-check.timer`(10분) → `.service`(`DynamicUser=yes`, `SupplementaryGroups=adm`) → `/usr/local/bin/mysite-attack-check`. 디스크 알림과 같은 `OnFailure=` 경로
  - 방금 끝난 10분 구간만 봐서 같은 요청으로 두 번 울리지 않는다
  - 같은 기준을 과거 로그에 적용하면 알림 0건
  - 시험: `/health?test=%3Cscript%3E`를 보내 200을 받게 함 → 디스코드 알림 도착 확인
- [ ] (검토) FastAPI `/docs`, `/openapi.json`이 공개되어 있음 → 운영에서 끌지 정하기

**기타**
- [ ] (선택) Nginx `client_body_buffer_size` 64k: 그림 저장(약 20KB)이 디스크 임시 파일을 거치지 않게 함. 대신 연결마다 메모리를 더 쓴다 (#12)

## 3단계 — 쿠버네티스 (요약)

- k3s + ArgoCD로 이전, 무중단 배포 중 WebSocket 연결 처리, graceful shutdown
- CKA 공부와 같이
- 공고: 🅓 Kubernetes, CI/CD, MSA
