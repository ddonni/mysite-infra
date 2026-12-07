# mysite-infra

mysite 백엔드(FastAPI + PostgreSQL + WebSocket)를 Render 무료 플랜에서 AWS의 직접 운영하는 리눅스 서버로 옮기는 프로젝트.

**2026-10-18 전환 완료. 실제 사용자가 쓰는 서비스를 EC2 한 대에서 직접 운영하고 있다.**

## 한눈에 보기

- **무엇을 했나**: 관리형 PaaS(Render)와 관리형 DB(Neon)에서 돌던 앱을, 직접 만든 VPC 안의 EC2 한 대로 옮겼다. 리눅스 보안 세팅, PostgreSQL, systemd, Nginx(WebSocket 포함), HTTPS, 백업까지 직접 구성했다.
- **전환**: 절차서([CUTOVER.md](CUTOVER.md))를 먼저 쓰고, 롤백 계획을 세운 뒤 전환했다. 최종 덤프와 서버 DB의 행 수가 일치하는 것을 확인했다.
- **운영**: 자동 보안 업데이트와 재부팅(다운타임 약 19초), 매일 백업 + 복구 훈련(RPO 24시간, DB 복원 0.8초), 앱이 죽으면 3초 안에 자동으로 다시 뜬다.
- **장애 실험**: 앱 강제 종료, DB 중지, 디스크 100%를 일부러 일으켰다. 예측과 결과를 비교하고, 그 과정에서 숨어 있던 문제 두 개를 찾아 고쳤다.
- **자동화 (2단계)**: main에 push하면 테스트 → 통과한 그 커밋만 EC2에 배포(GitHub OIDC + SSM, 키·SSH 없음) → 실패하면 디스코드. 손으로 만든 운영 인프라 17개를 Terraform으로 import해서 `plan` No changes, 서버는 한 번도 재시작하지 않았다.
- **쿠버네티스 로컬 실습 (3단계 준비)**: 같은 앱과 DB를 PC의 kind 클러스터에 올렸다. `replicas: 2`로 띄우자 운영(앱 1개)에서는 드러나지 않던 **기동 마이그레이션 경쟁 조건**이 나왔고, PostgreSQL advisory lock으로 고친 뒤 고치기 전과 후를 같은 조건에서 비교했다. → [아래](#쿠버네티스-로컬-실습-k8s)
- **트러블슈팅 16건**: [TROUBLESHOOTING.md](TROUBLESHOOTING.md). 특히 아래 세 건.
  - **#7 비밀번호 노출 → 교체**: 교체한 뒤 예전 비밀번호가 실제로 거절되는 것까지 확인했다.
  - **#10 "가끔 나는 500"**: 원인은 새벽 자동 업데이트가 DB를 재시작한 것이었다. 고치기 전 버전으로 되돌려 같은 조건에서 500이 나는 것까지 보여 주는 대조 실험으로 검증했다.
  - **#12 디스크 100%**: 같은 500인데 이번에는 앱이 아니라 Nginx가 냈다. 응답 크기와 로그를 근거로 출처를 갈랐다.
- **비용**: 월 약 $12 + VAT(추정). 이 중 퍼블릭 IPv4 요금이 $3.65로 서버 요금의 절반 가까이 된다.

| 문서 | 내용 |
|---|---|
| [ROADMAP.md](ROADMAP.md) | 단계별 체크리스트와 완료 확인 |
| [MEASUREMENTS.md](MEASUREMENTS.md) | 이사 전후 측정, 메모리·디스크, 백업·복구, 비용 |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | 증상 → 원인 추측 → 확인한 것 → 진짜 원인 → 해결 → 배운 점 |
| [CUTOVER.md](CUTOVER.md) | 전환 절차서, 전환 기간의 롤백 계획, 실행 기록 |
| [terraform/](terraform/README.md) | 운영 인프라 코드(import 방법, 실행 방법, 아직 밖에 있는 것) |
| [k8s/](k8s/) | 로컬 kind 실습용 매니페스트(클러스터, PostgreSQL, 백엔드) |

## 구성도

```mermaid
flowchart LR
    user([브라우저])
    me([관리자])

    subgraph gh[GitHub]
        pages[GitHub Pages<br/>프런트 정적 파일]
    end

    subgraph aws[AWS 서울 ap-northeast-2]
        subgraph vpc[직접 만든 VPC · 퍼블릭 서브넷]
            sg{{보안그룹<br/>인바운드 80/443만}}
            subgraph ec2[EC2 t4g.micro · Ubuntu 24.04 · Elastic IP]
                nginx[Nginx :80/:443<br/>Let's Encrypt · WebSocket 프록시]
                app[uvicorn :8000 127.0.0.1<br/>systemd · 앱 전용 계정]
                pg[(PostgreSQL 18<br/>127.0.0.1:5432)]
                backup[백업 timer 03:30<br/>pg_dump]
                ssm[SSM 에이전트]
            end
        end
        photos[(S3 사진 버킷<br/>records/* 공개 읽기)]
        backups[(S3 백업 버킷<br/>비공개 · 14일 만료)]
        ssmsvc[SSM Session Manager]
    end

    user -- "HTML/JS" --> pages
    user -- "API · WSS<br/>mysite-ddonni.duckdns.org" --> sg --> nginx --> app --> pg
    user -- "사진 GET" --> photos
    app -- "PutObject (EC2 역할)" --> photos
    backup --> pg
    backup -- "PutObject (EC2 역할)" --> backups
    me -- "IAM + MFA" --> ssmsvc
    ssm -- "서버가 먼저 나가는 연결" --> ssmsvc
```

- 인바운드로 열린 포트는 80/443뿐이다. SSH(22), uvicorn(8000), PostgreSQL(5432)은 밖에서 닿지 않는다.
- 서버에는 AWS 액세스 키가 없다. 앱과 백업 모두 EC2 역할의 임시 자격 증명으로 S3에 쓴다.

## 선택 근거

### 계정 접근: IAM 사용자 + Admin 그룹 + MFA (1-1)

- **IAM Identity Center 대신 IAM 사용자**: Identity Center는 여러 AWS 계정에 한 번 로그인(SSO)하고 임시 자격 증명을 발급해 주는 서비스다. 계정 하나, 사용자 하나인 개인 프로젝트에서는 그 이점이 거의 없고 Organizations 설정까지 필요해서 IAM 사용자를 골랐다. 대신 IAM 사용자는 오래 쓰는 비밀번호를 갖게 되므로, 그 단점은 MFA로 보완한다.
- **사람과 기계의 권한 분리**: `AdministratorAccess`는 콘솔에서 인프라를 직접 만드는 **사람(나)** 에게만 준다. 이 사용자는 콘솔 전용이라 액세스 키를 만들지 않는다. 서버(EC2)나 배포(GitHub Actions) 같은 **기계**에는 장기 액세스 키를 쓰지 않고, 필요한 권한만 담은 IAM 역할을 준다(EC2 인스턴스 프로파일, GitHub OIDC). 최소 권한 원칙은 이 기계용 권한에 적용한다.
- **넓은 권한을 지키는 장치**:
  - 예방: 루트와 IAM 사용자 모두 MFA / IAM 사용자에 액세스 키 없음 / 루트는 일상적으로 쓰지 않고 루트 액세스 키도 없음 / 공용 PC(학원)에는 키를 저장하지 않고 쓰고 나면 로그아웃
  - 탐지: 예산 알림. 예방 장치가 뚫려도 비정상적인 청구액으로 알아챌 수 있다.

### 네트워크: 직접 만든 VPC + 퍼블릭 서브넷 하나 (1-2)

요청이 들어오는 길: **인터넷 → IGW(VPC의 출입문) → 라우팅 테이블(서브넷에 연결, "밖은 IGW로") → 서브넷(AZ 하나) → 보안그룹(서버에 붙은 방화벽) → EC2**

- **기본 VPC 대신 직접 구성**: 각 부품이 무슨 역할을 하는지 손으로 만들어 보면서 이해하려고. 2단계에서 Terraform으로 코드화한다.
- **"퍼블릭"은 라우팅 테이블 한 줄로 정해진다**: 서브넷에 "퍼블릭" 옵션은 없다. 연결된 라우팅 테이블에 `0.0.0.0/0 → IGW`가 있으면 퍼블릭이다. 누가 들어올 수 있는지는 서브넷이 아니라 보안그룹이 정한다.
- **메인 라우팅 테이블은 비워 두고, 퍼블릭용 테이블을 따로 만들어 명시적으로 연결**: 메인 테이블에는 `local`만 있다. 나중에 서브넷을 만들고 연결을 깜빡해도 기본값이 프라이빗이라 실수로 인터넷에 노출되지 않는다(안전한 기본값). 퍼블릭/프라이빗 경계도 분명해진다.
- **기본 보안그룹은 쓰지 않고 웹 서버용 보안그룹을 새로 만듦**: 기본 그룹은 리소스를 만들 때 자동으로 선택되기 쉬워서, 거기에 포트를 열면 의도치 않은 리소스까지 열린다.
- **인바운드는 80/443만**:
  - 22(SSH)는 열지 않고 **SSM Session Manager**로 접속한다. 22번을 인터넷에 열면 봇이 계속 비밀번호를 대입해 본다. "내 IP만 허용"은 집과 학원의 IP가 달라서 관리하기 번거롭다. SSM은 열린 포트 없이 IAM + MFA로 인증하고, 접속 기록이 CloudTrail에 남는다.
  - 8000(uvicorn)도 열지 않는다. Nginx가 80/443을 받아서 서버 안에서 넘겨 준다.
- **아웃바운드는 전체 허용(기본값) 유지, 트레이드오프를 알고 선택**:
  - 보안그룹은 stateful이라 들어온 요청의 응답은 아웃바운드 규칙과 상관없이 나간다. 아웃바운드 규칙이 막는 건 서버가 먼저 거는 연결뿐이다.
  - 서버는 apt, pip, S3, Neon(`pg_dump`), Let's Encrypt 등으로 밖에 나가야 하고, 이 목적지들의 IP는 계속 바뀌어서 IP로 막는 건 관리 비용이 크다.
  - 대가: 서버가 털리면 데이터가 밖으로 나갈 수 있다. 진짜 방어선은 인바운드 최소화, SSM, IAM 역할(최소 권한) 쪽에 둔다.
  - 나중에 해 볼 것: 목적지는 전체로 두고 포트만 80/443(+DB 포트)으로 좁히기
- **NAT 게이트웨이 없음**: 켜 두기만 해도 월 수만 원이 나간다. 프라이빗 서브넷이 아직 필요 없어서 만들지 않았다.

### 서버: EC2 `t4g.micro` + SSM 접속 (1-3)

- **ARM(`t4g`)**: 같은 급의 x86(`t3`)보다 싸다. 앱은 Docker 없이 venv로 돌리고, C 확장 패키지인 `psycopg2-binary`도 Python 3.12 + Linux `aarch64`용 wheel이 있어서 ARM에서 문제가 없다.
- **`micro`(1GB) + 스왑**: PostgreSQL + uvicorn 워커 1개 + Nginx를 합쳐 평소 약 500~650MB로 추정했다(데이터는 약 8MB). 설치·복원·백업처럼 순간적으로 메모리가 튈 때 OOM killer가 DB를 죽이지 않도록 스왑을 둔다. 실제 사용량을 재 보고 모자라면 중지 → 타입 변경으로 올린다.
- **키 페어 없음, SSM Session Manager로 접속**: 22번을 열 필요가 없다. SSM 에이전트가 서버에서 AWS로 **먼저 나가서** 연결을 맺기 때문에 인바운드 포트가 필요 없고, 대신 서버가 밖으로 나갈 수 있도록 퍼블릭 IP가 있어야 한다. 대가로, 에이전트가 고장 나면 비상 접속 수단이 없다(디스크를 떼서 다른 서버에 붙여 고쳐야 함).
- **EC2 역할(`ec2.amazonaws.com`이 맡음)에는 지금 `AmazonSSMManagedInstanceCore`만 붙임**: S3 권한은 앱을 올리는 1-6에서, 버킷 하나로 범위를 좁혀 **같은 역할에** 추가한다. 쓰지 않는 권한은 미리 주지 않고, 버킷도 서울로 옮길 수 있어서 확정된 뒤에 쓴다. 서버에는 액세스 키를 두지 않는다. boto3가 역할의 임시 자격 증명을 메타데이터에서 자동으로 가져온다.
- **IMDSv2만 허용**: 메타데이터(`169.254.169.254`)는 역할의 임시 자격 증명을 내준다. v1은 GET 한 번에 답해서 SSRF(앱을 속여 대신 요청하게 하는 공격)로 자격 증명이 새어 나갈 수 있다. v2는 PUT으로 토큰을 받고 헤더에 넣어야 해서 대부분의 SSRF를 막는다. 토큰 없이 요청하면 401, 토큰을 넣으면 인스턴스 ID가 나오는 걸 직접 확인했다.
- **디스크 8GB(기본값)**: 일부러 작게 두고, 1-11에서 가득 차는 상황과 무중단 확장(볼륨 수정 → 파티션·파일 시스템 확장)을 연습한다.

### 리눅스 기본 세팅 (1-4)

- **sshd를 끔**: 키 페어 없이 SSM으로만 접속하니 sshd는 쓰이지 않는 서비스다. 보안그룹이 22번을 막고 있어도 서버 쪽에서도 22번을 아무도 듣지 않게 해서 두 겹으로 막는다(심층 방어). Ubuntu 24.04는 socket activation 방식이라 `ssh.socket`이 22번을 듣고 있다가 접속이 오면 `ssh.service`를 깨운다. 그래서 둘 다 disable했다. 패키지는 지우지 않아서 필요하면 SSM으로 들어가 다시 켤 수 있다.
- **작업용 사용자**: SSM이 만든 `ssm-user`(sudo 가능)가 그 역할을 한다. 앱은 1-6에서 로그인할 수 없는 전용 사용자로 실행한다.
- **ufw**: 들어오는 건 기본 차단, 나가는 건 허용, 80/443만 연다. SSM은 서버가 밖으로 나가는 연결이라 22번을 열지 않아도 끊기지 않는다. 보안그룹과 겹치게 두는 이유: 보안그룹을 실수로 넓게 열어도 서버가 한 번 더 막고, 1-5의 PostgreSQL(5432)처럼 내부에서만 쓸 포트도 두 겹으로 막힌다.
- **자동 보안 업데이트 + 자동 재부팅 04:00(KST)**: Ubuntu 24.04는 `unattended-upgrades`가 기본으로 켜져 있어서 확인만 했다(`20auto-upgrades`의 `"1"` = 1일마다, 실제 실행은 `apt-daily*.timer`). 커널 패치는 재부팅해야 적용되는데, 사용자가 적어 새벽 1~2분 중단은 감수할 수 있어서 자동 재부팅을 켰다. 업데이트는 아침 6시쯤 돌기 때문에 다음 날 새벽에 적용된다. 원본(`50unattended-upgrades`)은 건드리지 않고 `52unattended-upgrades-local`로 덮어썼다. 패키지 업데이트 때 설정 파일 충돌을 피하려는 것이다. 적용 여부는 `apt-config dump`로 확인했다.
- **시간대 Asia/Seoul**: 로그 시각을 읽기 쉽게 하고, 재부팅 시각처럼 시간을 적는 설정이 한국 시간 기준이 되게 하려고. UTC 그대로였다면 "04:00"이 한국 시간 오후 1시가 됐다.
- **스왑 1GB(`/swapfile`), swappiness 10**: RAM이 1GB라 설치·복원·백업처럼 순간적으로 메모리가 튈 때 OOM killer가 DB를 죽이지 않게 하는 완충재다. 실제 쓸 수 있는 디스크가 6.8G밖에 안 되고(남은 공간 4.8G), 스왑을 많이 쓰는 상태 자체가 느려서 못 쓰는 상태라 1GB로 잡았다. swappiness를 기본 60에서 10으로 내려서 평소에는 RAM만 쓰고 위급할 때만 스왑을 쓰게 했다. 스왑에는 메모리 내용(비밀번호 등)이 그대로 내려가므로 권한은 600이다.

### DB: 서버 안의 PostgreSQL 18 (1-5)

- **버전 18, PostgreSQL 공식 저장소(PGDG)에서 설치**: Neon이 18이다. `pg_dump`는 자기 버전 이하의 서버만 덤프할 수 있고, 새 버전의 덤프를 옛 버전에 복원하는 건 보장되지 않는다. 그래서 버전을 맞췄다. Ubuntu 24.04 기본 저장소에는 16까지만 있어서 PGDG 저장소를 서명 키와 함께 추가했다.
- **앱 전용 롤 `mysite`, 슈퍼유저 아님**: 슈퍼유저는 모든 권한 검사를 건너뛰고, `COPY ... FROM PROGRAM`으로 서버에서 리눅스 명령까지 실행할 수 있다. 앱이 슈퍼유저면 SQL 인젝션 하나가 곧 서버 장악이 된다. 앱 롤은 로그인만 가능하고, DB `mysite`의 **소유자**로 지정해서 Alembic이 자기 DB 안에서 테이블을 만들고 바꿀 수 있게 했다(PostgreSQL 15부터 `public` 스키마는 DB 소유자가 쓸 수 있다). 나중에 마이그레이션용 롤과 실행용 롤을 나누는 것도 고려할 수 있다.
- **비밀번호는 `\password`로 설정**: `CREATE ROLE ... PASSWORD '...'`는 psql 기록 파일에 평문으로 남는다. `\password`는 프롬프트로 받아 해시해서 보낸다.
- **5432번은 네 겹으로 막는다**: 보안그룹(80/443만), ufw(80/443만), `listen_addresses = 'localhost'`(Ubuntu 기본값, `127.0.0.1:5432`에서만 들음), `pg_hba.conf`(127.0.0.1에서 온 TCP 접속만 `scram-sha-256` 비밀번호로 인증). 앱과 DB가 같은 서버에 있어서 외부에 열 이유가 없다.
- **인증 경로 두 가지**: `local` + `peer`는 소켓 파일로 접속하면서 리눅스 사용자 이름과 DB 롤 이름이 같을 때 통과한다(관리자는 `sudo -u postgres psql`). 앱은 `-h 127.0.0.1`(TCP) + 비밀번호로 접속한다. `ssm-user`가 `-h` 없이 `mysite`로 접속하면 peer 인증에서 거절된다.

### 앱 실행: systemd + 로그인할 수 없는 전용 계정 (1-6)

- **코드와 venv는 root 소유, 앱은 `mysite` 계정(nologin)으로 실행**: 인터넷 입력을 직접 처리하는 계정이 가장 먼저 털린다. 그래서 그 계정은 코드를 고칠 수 없게 했다. 털려도 백도어를 심을 수 없다. 앱은 디스크에 쓸 일이 없다(사진은 S3, 로그는 journald).
- **환경변수는 `/etc/mysite/backend.env`(root, 600)**: systemd가 root로 읽어서 넣어 준 뒤 `mysite` 계정으로 앱을 실행한다. 그래서 앱 계정 자신도 파일을 읽을 수 없다. AWS 키는 넣지 않는다. 비밀 값 4개는 2026-12-02부터 이 파일에 없다 → [아래](#비밀-값-ssm-parameter-store-2단계).
- **systemd 하드닝**: `NoNewPrivileges`, `ProtectSystem=strict`(시스템 전체 읽기 전용), `ProtectHome`, `PrivateTmp`. 이 중 `ProtectHome`이 libpq의 SSL 기본 동작과 부딪쳐서, 새 DB 연결마다 SSL 시도가 실패하고 있었다. 1-11 장애 실험에서 발견해 `sslmode=disable`로 고쳤다(#11). 같은 서버 안의 연결이라 암호화할 대상이 없다.
- **`Restart=always`**: `kill -9`를 해도 3초 안에 새 프로세스로 뜬다. 대신 계속 죽는 앱도 겉으로는 살아 있는 것처럼 보인다. 그래서 `restart counter`를 함께 본다(#8).
- **Docker 대신 venv + systemd**: 1단계 목표가 리눅스 서비스 운영 자체를 익히는 것이라서, 프로세스·계정·권한·로그를 OS 수준에서 직접 다뤘다. 컨테이너는 3단계에서 다룬다. 먼저 PC의 kind 클러스터로 실습하고 있다([아래](#쿠버네티스-로컬-실습-k8s)).

### 사진 저장: 이 계정 서울 리전에 새 버킷 + EC2 역할 (1-6)

- 예전 버킷은 **어느 계정 것인지 확인되지 않는 다른 AWS 계정**에, 그것도 실수로 시드니에 있었다. 교차 계정으로 권한을 맞추는 대신, 이 계정 서울 리전에 새로 만들었다. 모든 리소스가 한 계정에 모이고, 장기 키가 필요 없어진다.
- 앱 코드가 하는 일은 `put_object` 하나뿐이고, 키는 항상 `records/<uuid>`다. 그래서 역할에는 **`s3:PutObject` on `records/*`만** 줬다. 버킷 맨 위에 쓰기를 시도하면 `AccessDenied`가 나는 것으로 범위를 확인했다.
- 버킷 정책으로 `records/*`만 공개 읽기를 허용했다. ACL로 공개하는 길은 막았다. 목록 보기(ListBucket)는 주지 않았다.
- 예전 사진은 DB에 전체 URL로 저장돼 있어서 예전 버킷에서 계속 보인다. 새 버킷으로 옮기는 건 병행 운영이 끝난 뒤에 한다.

### Nginx 리버스 프록시 + WebSocket (1-7)

- **WebSocket**: `proxy_http_version 1.1` + `Upgrade`/`Connection` 헤더(`map $http_upgrade`). 3분 넘게 연결을 유지해서 확인했다. 서버와 클라이언트가 20초마다 ping을 보내서 Nginx의 기본 60초 유휴 타임아웃에 걸리지 않는다.
- **`X-Forwarded-For $remote_addr` (덧붙이기가 아니라 덮어쓰기)**: 앱의 방 생성 제한은 이 헤더의 **첫 번째 값**을 방문자 IP로 쓴다. 흔한 예제처럼 `$proxy_add_x_forwarded_for`로 덧붙이면, 방문자가 가짜 값을 보내서 제한을 우회할 수 있다.
- **`client_max_body_size 11m`**: 앱의 업로드 한도(10MB)보다 살짝 크게 했다. 기본값 1MB면 큰 사진이 Nginx에서 413으로 막힌다.

### 도메인·HTTPS: DuckDNS + Let's Encrypt (1-8)

- **무료 서브도메인(DuckDNS)**: 개인 프로젝트라 도메인을 사지 않았다. 대가로 DNS를 남의 무료 서비스에 맡긴다. DuckDNS 토큰은 비밀 값으로 다룬다.
- **Elastic IP**: 도메인이 가리킬 IP가 바뀌면 안 된다. 대가로, 인스턴스를 꺼도 IP 요금이 계속 나간다.
- **certbot `--nginx --redirect`**: HTTP는 HTTPS로 301 리다이렉트한다. 인증서는 90일짜리라 **자동 갱신이 실제로 예약돼 있는지**(`certbot.timer`)와 **갱신이 성공하는지**(`renew --dry-run`)까지 확인했다.

### 전환: 롤백 스위치는 문제가 생길 시스템 바깥에 (1-9)

- 전환 스위치는 프런트 `config.js`의 `API_BASE` 한 줄이다. 롤백도 그 커밋을 revert하면 된다. 롤백 스위치가 GitHub에 있으니, **EC2가 통째로 죽어도 되돌릴 수 있다.** Nginx 설정으로 되돌리는 방식은, 고장 난 서버로 고장을 해결해야 해서 롤백 수단이 될 수 없다.
- **자동 장애 조치는 하지 않았다**: "EC2가 죽으면 자동으로 Render로" 방식을 검토했다. 하지만 Render가 보는 Neon은 전환 시점에 멈춘 데이터라, DB가 두 갈래로 갈라지는 **스플릿 브레인**이 생긴다. DB가 하나인 구성에서는 수동 롤백 + 백업이 더 안전하다.
- 코드와 DB는 같은 시점의 것이어야 한다. 리허설 때 서버 코드가 DB보다 오래돼서 앱이 무한 재시작한 적이 있다(#8). 그래서 전환 절차에 "서버 코드를 운영과 같은 커밋으로 맞춘다"를 넣었다.
- **병행 운영 일주일 뒤 Render·Neon 삭제 (2026-10-25)**: 그사이 콜드 스타트 비교 측정을 마치고, 예전 사진을 새 버킷으로 옮겼다(#13). 지우면 롤백할 곳이 사라진다. 대신 매일 백업과 복구 훈련으로 대비했다. 쓰지 않는 Neon에는 방 토큰이 든 사본이 남아 있었고, Render 환경변수에는 다른 계정의 장기 키가 있었다. 그래서 지우는 쪽이 보안상으로도 낫다고 판단했다.

### 백업: systemd timer → 비공개 S3, 서버는 지울 수 없음 (1-10)

- 매일 03:30 `pg_dump -Fc`를 실행해서 비공개 버킷에 올린다. `postgres` 계정의 peer 인증을 써서 **비밀번호 파일이 필요 없다.**
- 사진 버킷과 분리했다. 사진 버킷에는 공개 읽기 정책이 있어서, 실수 하나로 DB 덤프가 공개될 수 있다.
- **서버에는 삭제 권한이 없다**(Put/Get만). 오래된 백업은 S3 수명 주기 규칙이 14일 뒤 지운다. 서버가 털려도 공격자가 백업을 지울 수 없다.
- 백업은 복원해 보기 전까지는 백업이 아니다. S3에서 내려받아 새 DB에 복원하고, 행 수가 운영 DB와 같은지 확인했다(0.823초).

### 장애 실험에서 나온 2단계 할 일 (1-11)

| 실험에서 본 것 | 2단계에서 할 일 |
|---|---|
| DB가 죽어도 `/health`는 healthy (#11) | ~~DB까지 확인하는 readiness 체크~~ → `/health/db` 완료 (10/27) |
| 디스크 100%에서 장애 순간의 로그가 사라짐 (#12) | ~~디스크 사용률 80% 알림~~ → 10분마다 디스크·메모리 검사 완료 (10/28) |
| 백업이 실패해도 아무도 모름 | ~~백업 실패 알림~~ → systemd `OnFailure=` → 디스코드 완료 (10/28) |
| 서버가 통째로 죽으면 서버 안에서는 알릴 수 없음 | ~~바깥 감시~~ → 도쿄 Lambda가 5분마다 `/health/db` 확인 완료 (10/28) |
| 서버에서 손으로 `git pull` → 재시작 (테스트와 무관) | ~~배포 자동화~~ → 테스트 통과 → OIDC → SSM으로 그 커밋만 배포, 실패하면 디스코드 완료 (10/28) |
| 서버를 잃으면 재구축에 수 시간 | ~~인프라 코드화~~ → 운영 중인 네트워크·EC2·바깥 감시를 Terraform으로 import, `plan` No changes (11/06). 서버 안 설정(Nginx, systemd 등)은 아직 손으로 |

### 배포 자동화: GitHub OIDC → SSM (2단계)

- **GitHub에 AWS 키를 두지 않는다**: Actions가 OIDC 토큰으로 IAM 역할을 잠깐 빌린다. 신뢰 정책은 이 레포의 `main` 브랜치만 허용하고, 권한은 이 인스턴스 하나에 `SendCommand`와 결과 조회뿐이다.
- **SSH 대신 SSM `send-command`**: 서버는 여전히 22번을 열지 않는다. 서버의 `mysite-deploy <SHA>`가 그 커밋으로 `checkout --detach` → 재시작한다. `git pull`이 아니어서, 테스트하는 사이 main에 들어온 커밋은 테스트 없이 올라가지 않는다.
- **배포 뒤 확인**: `/health/db`를 20초 간격으로 3번 찔러 한 번이라도 200이면 성공이고, 어느 단계든 실패하면 디스코드로 알린다. 자동 롤백은 하지 않는다(DB 변경이 들어간 배포는 코드만 되돌리면 안 되는 경우가 있어서, 아래 "롤백·복구 방법").
- 자세한 구성과 첫 실패(#15, OIDC `sub` 형식)는 [ROADMAP.md](ROADMAP.md) 2단계에.

### 인프라 코드화: 새로 만들지 않고 import (2단계)

- **이미 운영 중인 것을 장부에 등록**: VPC·서브넷·IGW·라우팅·보안 그룹·EC2·Elastic IP(서울)와 바깥 감시 Lambda 일체(도쿄), 17개. 새로 만들어 갈아타면 IP와 서버가 바뀌어서, 지금 것을 그대로 `import`했다. 끝난 기준은 `terraform plan`이 **No changes**.
- **실행은 AWS CloudShell에서**: 콘솔 로그인 권한을 그대로 쓰니 공용 PC(학원)에 액세스 키를 남기지 않는다. state는 S3에 두고 `use_lockfile`로 잠근다.
- **사고 방지**: 바꾸면 교체(`-/+`)되는 값(AMI, 서브넷, 디스크 암호화 등)은 지금 값 그대로 적고, 운영 서버·EIP·VPC·서브넷·보안 그룹에 `prevent_destroy`를 걸었다. 공개 레포라 계정 ID는 코드에 적지 않는다(`data.aws_caller_identity`).
- **코드로 옮기다 보인 것**: 루트 디스크가 암호화돼 있지 않음(바꾸려면 디스크 교체), CPU 크레딧 `unlimited`, Lambda 로그 보관이 무기한(→ 30일로 바꿈).
- 방법과 실행 명령은 [terraform/README.md](terraform/README.md)에.

### 비밀 값: SSM Parameter Store (2단계)

- **디스크에 비밀을 두지 않는다**: DB 주소, 방 토큰 서명 키, 외부 API 키 2개를 `/mysite/backend/` 아래 SecureString으로 옮겼다. 서버 디스크(`/etc/mysite/backend.env`)에는 비밀이 아닌 설정 4개만 남았다. Secrets Manager 대신 Parameter Store를 고른 이유: 자동 교체가 필요 없고, 표준 파라미터는 무료다. 암호화는 AWS 관리형 키(`aws/ssm`)라 `kms:Decrypt` 권한도 따로 필요 없다.
- **앱 코드는 그대로, systemd가 받아서 넘긴다**: drop-in의 `ExecStartPre=+/usr/local/bin/mysite-fetch-secrets`가 앱보다 먼저 root로 실행돼 값을 받고, 메모리 위 파일 시스템인 `/run/mysite/`(root 700, 파일 600)에 쓴다. `EnvironmentFile=-`로 그 파일을 앱에 넣는다. `/run`은 재부팅하면 비워지므로 시작할 때마다 새로 받는다.
- **못 받으면 앱을 띄우지 않는다(fail closed)**: 예전 값이나 빈 값으로 뜨면 문제가 숨는다. 스크립트가 실패하면 systemd가 앱을 시작하지 않고, 바깥 감시가 알린다. 파일은 임시 파일에 쓴 뒤 `os.replace`로 한 번에 바꿔서, 반쯤 쓴 파일을 앱이 읽는 일이 없다. 스크립트는 값을 출력하지 않고 이름만 출력한다.
- **권한은 경로 하나만**: EC2 역할에 `ssm:GetParametersByPath`를 `parameter/mysite/backend`에만 줬다. 이 API는 `/*`가 아니라 **경로 자체**에 권한을 검사한다(처음에 `/*`로 썼다가 AccessDenied).
- **확인한 것 (2026-12-02)**: 값이 맞는지는 출력하지 않고 해시로 비교, 재부팅 후 파일 생성 → 스크립트 → 앱 순서, 권한을 잠깐 떼면 AccessDenied + 종료 코드 1 + 기존 파일 그대로. 이 작업 도중 시험하지 않은 drop-in 때문에 3시간 42분 장애가 났다 → [#16](TROUBLESHOOTING.md).

### 공격 요청: 막을 것, 알릴 것, 기록만 할 것 (2단계)

SKT ALEPH 과정에서 연습용 경보를 block / alert / record로 나눠 봤다. 같은 방식을 이 서버의 실제 Nginx 접근 로그에 적용했다 (2026-12-07).

**로그에서 본 것** (서버에 남아 있던 13,471건)
- 처음에는 `.env`, `.git/` 같은 패턴 5개로 897건을 찾았다. 모두 404였다.
- 이 중 704건(78%)을 주소 7개가 보냈다. 7개 중 6개는 3분 24초 안에 끝났다. 나머지 주소 159개 중 145개는 한 번만 왔다.
- 7개 주소의 나머지 요청을 보고 `.php`와 인증 키 파일 이름을 규칙에 더했다. 걸리는 요청은 1,627건(약 12%)이 됐고, 그중 2xx는 0건이었다.

| 판정 | 대상 | 처리 |
|---|---|---|
| block | `.php`, 숨김 파일(`/.env`, `/.git` 등), 인증 키 파일 이름 | Nginx가 바로 404. 앱까지 가지 않는다 |
| alert | 공격으로 보이는 요청이 **2xx나 500**을 받음 | 디스코드 알림 |
| record | 나머지 공격 시도 | 접근 로그에만 남긴다 |

- **IP가 아니라 경로로 막는다**: 공격이 짧게 끝나서, 로그를 몇 분마다 보고 IP를 막으면 늦다. 회사나 공공 와이파이처럼 여러 사람이 같은 IP를 쓰면 정상 사용자까지 막힌다. 경로로 막으면 한 번만 오는 주소도 첫 요청부터 막는다.
- **공격 시도마다 알리지 않는다**: 쓸모없는 알림이 쌓이면 담당자가 무뎌져서 진짜 알림을 놓친다.
- **`/.well-known/`은 막지 않는다**: Let's Encrypt가 인증서를 갱신할 때 쓴다. 규칙을 넣은 뒤 `certbot renew --dry-run`으로 확인했다.
- **적용 확인은 본문으로 한다**: 막기 전에도 404라서 상태 코드로는 구분할 수 없다. 앱의 404는 JSON, Nginx의 404는 HTML이다.
- **응답 헤더**: Nginx 버전을 숨기고 `Strict-Transport-Security`, `X-Content-Type-Options`, `X-Frame-Options`를 넣었다. `always`를 붙여 404 같은 오류 응답에도 나간다. GitHub Pages가 내주는 화면에는 적용되지 않는다.
- **한계**: 막기 전에도 뚫린 요청은 찾지 못했으니, 구멍을 고친 것이 아니라 방어선을 하나 더한 것이다. 접근 로그에는 POST 본문이 없어서 본문에 담긴 공격은 찾지 못한다. 2xx는 공격 성공이 아니라 사람이 확인할 신호다.

검사 코드: [monitor/attack_log_check.py](monitor/attack_log_check.py)

## 쿠버네티스 로컬 실습 (k8s/)

운영 서버(1GB)에는 쿠버네티스를 올리지 않는다. 대신 PC의 **kind**(Docker 컨테이너를 노드로 쓰는 클러스터)에 같은 앱과 DB를 올려서, EC2에서 손으로 풀었던 문제를 쿠버네티스가 어떻게 다루는지 본다. 운영과는 별개다.

| 파일 | 내용 |
|---|---|
| [k8s/kind.yaml](k8s/kind.yaml) | 노드 하나짜리 클러스터 `mysite-lab`. NodePort 30080을 PC의 `127.0.0.1:8080`으로 연다 |
| [k8s/postgres.yaml](k8s/postgres.yaml) | PostgreSQL 18 StatefulSet 하나 + 1Gi PVC, readiness는 `pg_isready` |
| [k8s/backend.yaml](k8s/backend.yaml) | 백엔드 Deployment `replicas: 2`, 롤링 업데이트(`maxUnavailable: 0`), probe 세 개, NodePort Service |
| [k8s/monitoring-values.yaml](k8s/monitoring-values.yaml) | Prometheus·Grafana(Helm 차트 kube-prometheus-stack 94.1.0)에 넘기는 설정 |

### 실행 방법 (Git Bash, 저장소들의 상위 폴더에서)

```bash
kind create cluster --config mysite-infra/k8s/kind.yaml
docker build -t mysite-backend:lab mysite-backend
kind load docker-image mysite-backend:lab --name mysite-lab   # 노드 안의 이미지 창고로 복사 (EKS라면 ECR이 하는 일)
kubectl create namespace mysite
kubectl -n mysite create secret generic db --from-literal=password=$(openssl rand -hex 16)
kubectl apply -f mysite-infra/k8s/postgres.yaml -f mysite-infra/k8s/backend.yaml
kubectl -n mysite get pods -w
curl localhost:8080/health/db
kind delete cluster --name mysite-lab   # 다 쓰면
```

관측(Prometheus·Grafana):

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install monitoring prometheus-community/kube-prometheus-stack --version 94.1.0   -n monitoring --create-namespace -f mysite-infra/k8s/monitoring-values.yaml
kubectl -n monitoring get secret monitoring-grafana -o jsonpath='{.data.admin-password}' | base64 -d; echo
kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80   # http://localhost:3000, 아이디 admin
```

- kind에서는 컨트롤러 매니저·스케줄러·etcd·kube-proxy가 노드 안 `127.0.0.1`에서만 지표를 내줘서 수집을 끈다. 켜 두면 설치하자마자 "수집 실패" 알림이 울려서 진짜 알림이 묻힌다.
- 차트 버전을 고정한다(`--version`). 없으면 다시 설치할 때 다른 버전이 깔릴 수 있다.

- 비밀번호는 매니페스트에 없다. 실행할 때 무작위로 만들어 Secret에 넣는다. Secret은 base64로 **인코딩**될 뿐 암호화가 아니라서, 실제 운영이라면 RBAC로 읽을 사람을 줄이고 etcd 암호화(KMS)나 External Secrets 같은 외부 저장소를 쓴다.

### probe 세 개 = 10/27에 나눈 두 health check

| probe | 경로 | 실패하면 |
|---|---|---|
| startupProbe | `/health` | 기동(마이그레이션 포함)이 끝날 때까지 다른 probe를 미룬다. 최대 60초 |
| livenessProbe | `/health` | 프로세스가 멈췄다고 보고 컨테이너를 재시작 |
| readinessProbe | `/health/db` | 재시작하지 **않고** Service 트래픽에서만 뺀다 |

DB가 죽었다고 앱을 재시작해 봐야 DB는 살아나지 않는다(#11). 그래서 DB 확인은 readiness에만 넣었다. EC2에서 `/health`와 `/health/db`를 나눈 이유가 그대로 쿠버네티스의 liveness/readiness 구분이 된다. 파드가 `Running`이어도 `READY 0/1`이면 트래픽을 받지 않는다.

### 발견: 앱 두 개가 동시에 뜨면 마이그레이션이 부딪친다 (2026-11-06)

- **증상**: 빈 DB에 처음 배포했더니 백엔드 파드 하나가 `RESTARTS 1`. 다시 뜬 뒤에는 정상.
- **원인 찾기**: `kubectl describe pod`에서 이전 컨테이너가 `Error`로 끝난 것을 보고, `kubectl logs --previous`로 죽기 직전 로그를 봤다. 두 파드가 동시에 "`alembic_version` 테이블이 없다"고 판단해서 둘 다 만들려 했고, 늦은 쪽이 `already exists`로 죽었다. startup probe 실패는 결과였고 원인이 아니었다. readiness 실패는 재시작을 일으키지 않는다.
- **왜 운영에서는 안 보였나**: EC2에는 앱이 하나뿐이라 마이그레이션을 동시에 돌릴 일이 없었다.
- **해결**: 기동 마이그레이션을 PostgreSQL **advisory lock**(`pg_advisory_lock`)으로 감쌌다. 먼저 잡은 쪽이 마이그레이션하고, 기다린 쪽은 이미 최신인 것을 보고 아무것도 하지 않는다. 잠금은 연결이 끊기면 풀려서, 중간에 죽어도 남지 않는다(백엔드 `38bd385`).
- **검증**: 같은 조건(빈 DB, 파드 2개)으로 다시 띄워 두 파드 모두 `RESTARTS 0`, 두 번째 파드 로그에는 `Running upgrade`가 없는 것을 확인했다. 테스트 140개 통과.
- (대안) 마이그레이션을 앱 기동에서 떼어 배포 전 Job(ArgoCD PreSync 훅 등)으로 한 번만 돌리는 방법도 있다. 지금은 EC2 운영과 같은 코드로 두 환경이 다 돌게 하려고 잠금을 골랐다.

### 실험 1: DB를 멈추면? (2026-11-27, EC2 #11과 비교)

`kubectl -n mysite scale statefulset postgres --replicas=0`으로 DB를 약 12분 멈췄다가 `--replicas=1`로 되살렸다. 실행 전에 예측을 적었다.

| # | 예측 | 결과 |
|---|---|---|
| 1 | backend가 재시작된다 | **재시작 없음**(RESTARTS 그대로). 재시작은 liveness 실패로만 일어나는데, liveness(`/health`)는 DB를 보지 않는다 |
| 2 | READY가 바뀐다, 약 15초 뒤 | 두 backend 모두 `0/1`. 설정상 5초 간격 × 2번 연속 실패 = 약 10초. Prometheus 수집 간격이 30초라 그래프로는 잴 수 없었다 |
| 3 | `/health` 200, `/health/db` 500 | Service를 거치면 **둘 다 `Empty reply`**(연결 수준 실패). 파드에 직접 보내면 `/health` 200, `/health/db` 503 |
| 4 | DB를 켜면 저절로 회복 | 저절로 회복(사람 개입 없음) |
| 5 | Ready가 빠졌다 돌아옴, 재시작 +1 | Ready는 그대로 그려짐(16:56 → 0, 17:09 → 1), 최근 재시작 증가량은 내내 0 |

**3번을 확인한 방법**
- 가설: Ready가 아닌 파드에는 Service가 요청을 보내지 않는다.
- `kubectl -n mysite get endpoints backend` → 비어 있음. Service가 보낼 파드가 없어서 요청이 kube-proxy에서 끊겼고, 앱까지 가지 않았다.
- `kubectl -n mysite port-forward pod/<backend 파드> 8001:8000`으로 Service를 건너뛰니, 앱은 살아서 `/health` 200, `/health/db` 503을 줬다.

| | EC2 (#11) | 쿠버네티스 |
|---|---|---|
| 앱 프로세스 | 살아 있음 | 살아 있음, 재시작 안 함 |
| 사용자가 받는 응답 | 앱이 503 | 연결이 끊김(앱까지 안 감) |
| 판단하는 곳 | 앱이 요청마다 | readiness 결과를 보고 Service가 |

**배운 점** (내 말로)
- liveness가 실패해야 파드가 재시작되는데, liveness는 DB를 보지 않아서 재시작되지 않았다.
- 반대로 `/health`는 200이 올 줄 알았는데, 요청이 Service를 거쳐 Ready인 파드에게만 전달되기 때문에 예측이 틀렸다. 내 애플리케이션이라면 요청이 어떤 경로를 거쳐 도달하는지 머릿속에 확실히 꿰고 있어야겠다는 생각이 들면서 조금 부끄러웠다.

**생각할 것**: DB처럼 모든 파드가 같이 쓰는 것을 readiness에 넣으면, DB가 죽는 순간 파드가 **전부** 트래픽에서 빠진다. 사용자는 앱의 503 대신 연결 끊김을 받는다. 이게 나은가?
- DB가 없어도 동작하는 기능이 있다면 503을 내려주는 것보다 나은 방안이 있을 것 같다.
- 나라면 readiness는 파드 자신만 보게(`/health`) 하겠다. DB가 잘못된 거지 파드가 잘못된 게 아니니까. 원인을 정확히 알 수 있게 DB를 확인하는 감시는 따로 만들어 분리해야 한다고 생각한다. 그러면 DB가 죽어도 검색(`/api/search/*`)처럼 DB가 필요 없는 기능은 살아 있고, DB가 필요한 요청은 앱이 503으로 알려 준다.

### 다음 실험

- [ ] Prometheus 알림 규칙 하나: backend가 1분 넘게 Ready가 아니면 → 실험 1을 다시 해서 울리는지 확인 (대시보드는 11/27 완료)
- [ ] 롤링 업데이트 중에 계속 요청을 보내면: 배포 중 502(#14)가 사라지는지
- [ ] (여유가 되면) ArgoCD로 git에서 배포

## 월 비용

추정치(서울 리전 정가, 24시간 운영)다. 실제 청구액은 [MEASUREMENTS.md](MEASUREMENTS.md) 2-2에 기록한다.

| 항목 | 월 |
|---|---|
| EC2 `t4g.micro` | 약 $7.6 |
| 퍼블릭 IPv4 (Elastic IP) | $3.65 |
| EBS gp3 8GB | 약 $0.73 |
| S3 (사진·백업 수십 MB) | $0.1 미만 |
| 인터넷 아웃바운드 (월 100GB까지 무료) | $0 |
| **합계** | **약 $12 (+VAT 10%)** |

## 롤백·복구 방법

| 상황 | 방법 | 시간 |
|---|---|---|
| 앱 프로세스 죽음 | systemd가 자동으로 다시 띄움 | 3초 이내 |
| 배포한 코드에 문제 (DB 변경 없음) | main에서 `git revert` 커밋을 push → 자동 배포. 급하면 서버에서 `sudo mysite-deploy <이전 커밋 SHA 40자리>` | 1~2분 |
| 배포한 코드에 문제 (DB 변경 있음) | 아래 "DB 변경이 들어간 배포 되돌리기" | 수 분 |
| DB 데이터 손상·실수로 삭제 | 최신 S3 백업 → `pg_restore` | 1초 미만 (최대 24시간 데이터 손실) |
| 디스크 가득 참 | 원인 파일 삭제 → 서비스는 저절로 회복. 공간이 필요하면 EBS 확장(#12의 절차) | 수 분 |
| 서버·디스크를 통째로 잃음 | 네트워크·EC2는 [terraform/](terraform/)로 다시 만들고, 서버 안(1-4~1-8)은 손으로 구성 → S3 백업으로 복원 | 수 시간 (서버 안 설정 자동화가 남음) |

### DB 변경이 들어간 배포 되돌리기

마이그레이션은 앱이 기동할 때 자동으로 적용된다. 그래서 배포하면 코드와 DB가 같이 바뀐다. 이때 코드만 옛 버전으로 되돌리면, 옛 코드는 DB에 있는 새 리비전을 몰라서 시작하자마자 죽고 무한 재시작한다(#8).

- **애초에 되돌릴 일이 없게 나눠서 배포한다 (expand/contract)**: 먼저 **추가만 하는** 마이그레이션(새 컬럼·테이블, 옛 코드도 그대로 동작)을 배포한다. 새 코드가 안정된 걸 본 뒤에, **지우는** 마이그레이션을 따로 배포한다. 그러면 언제든 코드를 한 단계 되돌려도 DB와 맞는다.
- **그래도 되돌려야 하면 손으로, 순서대로**: ① 백업부터(`sudo systemctl start mysite-db-backup`) ② 새 코드가 있는 상태에서 `alembic downgrade <이전 리비전>`(되돌리는 방법은 새 리비전 파일에만 있음) ③ 바로 `sudo mysite-deploy <이전 SHA>`. ②와 ③ 사이에 새 코드가 재시작되면 마이그레이션을 다시 올려 버린다.
- 자동 롤백은 하지 않는다. 배포가 실패하면 디스코드 알림을 보고 사람이 위 둘 중 어느 경우인지 판단한다.

EBS 확장 절차는 [TROUBLESHOOTING.md](TROUBLESHOOTING.md) #12에 있다. 전환 기간(10/18~10/25)에는 Render로 되돌리는 롤백 A/B도 있었지만, Render·Neon을 지우면서 쓸 수 없게 됐다([CUTOVER.md](CUTOVER.md)에 기록만 남김).
