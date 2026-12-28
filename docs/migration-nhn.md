# NHN Cloud에 복사해 보기 (나의 방 / Archive Room)

> 상태: **0단계 완료(2026-12-23). 1단계부터는 아직 실행하지 않았다.**
> 목표: 운영 중인 AWS 구성을 **NHN Cloud에 똑같이 복사해 보고, 다른 점을 기록한 뒤 NHN 자원을 지운다.** 이전(전환)은 하지 않는다. 운영은 계속 AWS다.
> 이유: 2027년 1월부터 NHN Cloud를 주로 쓰는 회사에서 일한다. 입사 전에 손으로 익히는 것이 목적이고, 전환은 Render → EC2 때 이미 해 봤다. 요금이 정말 싸다면 나중에 청구서를 보고 이전을 다시 검토한다(부록 A).
> 이 문서는 계획서이면서 작업 기록이다. 단계를 진행하면서 결과와 "AWS와 다른 점"을 계속 채운다.

## 0. 원칙

1. **AWS 운영 환경은 건드리지 않는다.** 삭제·중지·설정 변경 모두 금지. AWS 쪽은 읽기만 한다(파일 내용 보기, 백업 내려받기).
2. **비밀 값은 코드·커밋·채팅에 넣지 않는다.** GitHub Secrets, NHN Secure Key Manager, 또는 서버의 root 600 파일에만 둔다. 명령은 비밀 값을 화면에 찍지 않게 짠다.
3. **되돌리기 어려운 작업은 실행 전에 묻는다.** 리소스 삭제, DNS 변경, DB 덮어쓰기, force push, 운영 프런트의 `API_BASE` 변경이 여기에 해당한다.
4. **설정을 바꾸면 적용됐는지 직접 확인한다.** 값만 바꾸고 끝내지 않는다. 재시작하고 요청을 보내서 새 값이 쓰이는 것을 본다(장애 #16의 교훈).
5. **NHN Cloud 기능은 공식 문서(docs.nhncloud.com)로 확인한다.** 확인하지 못한 것은 이 문서에 **[미확인]** 으로 표시하고, 해당 단계에서 콘솔이나 작은 실험으로 먼저 확인한다.

### 정한 것 (2026-12-23)

- **배포**: pull 배포(3-2). backend 저장소가 공개라서 서버에 GitHub 토큰이나 deploy key가 필요 없다.
- **리전**: KR1(판교).
- **범위**: 복사만 한다. 운영 프런트의 `API_BASE`, 기존 도메인 DNS, Lambda HEALTH_URL은 바꾸지 않는다.
- **주소**: NHN 서버에 새 DuckDNS 서브도메인을 붙인다(3-7). 프런트는 로컬에서만 이 주소로 붙여 확인한다.
- **끝**: 다 확인하면 NHN 자원을 지우고 요금이 멈췄는지 본다(8단계). NHN은 인스턴스를 중지해도 과금되고 Floating IP는 연결하지 않아도 과금되므로, "끄기"가 아니라 "지우기"로 끝낸다.

---

## 1. 현재 구조 (AWS, 저장소와 기록으로 확인한 내용)

| 영역 | 지금 구성 | 근거 |
|---|---|---|
| 서버 | EC2 t4g.micro (**ARM**, 1GB + swap 1GB), Ubuntu 24.04, 서울. gp3 8GB, 디스크 암호화 안 함 | `terraform/ec2.tf` |
| 네트워크 | VPC 10.0.0.0/24, 공개 서브넷 1개(10.0.0.0/28, 2a), IGW, Elastic IP | `terraform/network.tf` |
| 방화벽 | 보안 그룹 인바운드 80/443만. ufw도 80/443만 | `network.tf`, README |
| 접속 | **SSH 꺼 둠**(sshd·ssh.socket 비활성). SSM Session Manager로만 접속 | README |
| 서버 권한 | 액세스 키 없음. EC2 역할(`mysite-ec2-role`)이 임시 자격 증명을 줌. IMDSv2만 | `ec2.tf` |
| 앱 | FastAPI + uvicorn, venv, systemd. `mysite` 계정(nologin), 코드는 root 소유. 하드닝 옵션(NoNewPrivileges, ProtectSystem=strict 등) | README |
| DB | PostgreSQL 18(PGDG), 127.0.0.1에서만 받음. `mysite` 역할(일반 계정), scram 인증 | README |
| 설정 | `/etc/mysite/backend.env`(root 600): CORS_ORIGINS, S3_BUCKET_NAME, AWS_REGION, GOOGLE_CLIENT_ID | README |
| 비밀 | SSM Parameter Store `/mysite/backend/`: DATABASE_URL, KAKAO_REST_KEY, TMDB_TOKEN, ROOM_TOKEN_SECRET, ANTHROPIC_API_KEY. 시작 직전 `mysite-fetch-secrets`가 `/run/mysite/backend-secrets.env`로 내려받음. 실패하면 앱이 뜨지 않음 | README, ROADMAP |
| 그 외 서버 파일 | YTMUSIC_AUTH_FILE이 가리키는 인증 파일, `/etc/mysite/alert.env`(디스코드 웹훅) | 코드, README |
| 웹 서버 | Nginx + certbot(Let's Encrypt, 2027-01-16 만료). 업로드 11m, WebSocket, 공격 경로 404, 보안 헤더 | README |
| 도메인 | DuckDNS `mysite-ddonni.duckdns.org` → Elastic IP. 프런트는 `mysite/js/shared/config.js`의 `API_BASE`로 백엔드를 찾음 | config.js |
| 사진 | `app/storage.py`가 boto3로 공개 버킷 `mysite-photos-ddonni`의 `records/`에 올림. **URL을 `https://{bucket}.s3.{region}.amazonaws.com/...`로 직접 만들고, 이 전체 URL을 DB에 저장**. `uploaded_url_prefix()`로 아바타·노트 사진 URL을 검사 | `storage.py`, `schemas.py`, `notebook_routes.py` |
| 백업 | 매일 03:30 timer → `mysite-db-backup`(postgres 계정, peer) → `pg_dump -Fc` → boto3 `upload_file` → 비공개 버킷 `mysite-backups-ddonni/db/`. 14일 수명 주기. 서버 권한은 Put/Get만(삭제 불가). 복원 훈련은 `pg_restore`로 0.823초, 행 수 일치 | 세션 기록, README |
| 서버 안 알림 | 실패 시 `notify-failure@.service` → 디스코드. 10분마다 자원 점검(디스크 80%, 메모리 150MB), 공격 로그 점검 | README, `monitor/attack_log_check.py` |
| 바깥 감시 | 도쿄 Lambda `mysite-health-monitor`. 5분마다 HEALTH_URL(`/health/db`)을 20초 간격 3번 확인, 모두 실패하면 디스코드 | `monitor/lambda_function.py`, `terraform/monitor.tf` |
| 배포 | `mysite-backend/.github/workflows/ci.yml`: test(pytest, 189개) → main push일 때만 deploy. **GitHub OIDC로 AWS 역할을 받아** `ssm send-command`로 서버의 `/usr/local/bin/mysite-deploy <SHA>` 실행 → `/health/db` 3번 확인 → 실패 시 디스코드 | `ci.yml` |
| 서버 배포 스크립트 | SHA 형식 검사, flock, origin/main의 조상인지 확인, `checkout --detach`, pip, 재시작. 마이그레이션은 앱 시작 시(alembic, advisory lock) | README |
| Terraform | 위 자원 17개를 import해서 관리. state는 S3 `mysite-tfstate-ddonni`(`use_lockfile`). CloudShell에서 실행 | `terraform/` |
| OS | unattended-upgrades, 04:00 자동 재부팅, Asia/Seoul | README |
| 비용 | 월 약 $12 + VAT | README |

### 처음 요청서와 실제가 다른 부분

- **백업 형식**: `pg_dump | gzip`이 아니라 `pg_dump -Fc`(압축이 들어간 custom 형식)다. 복원은 `psql`이 아니라 **`pg_restore`** 로 한다. `psql -v ON_ERROR_STOP=1 --single-transaction`은 Neon → EC2 전환 때 plain SQL을 넣던 방법이다.
- **테스트 수**: 186개가 아니라 지금은 **189개**다(`tests/test_api.py`의 `def test_` 기준).
- **사진 저장소도 AWS 의존이다.** 요청서 목록에는 없지만 S3 버킷, 하드코딩된 amazonaws URL, DB에 저장된 기존 사진 URL을 함께 옮겨야 한다. 이 문서에서 가장 손이 많이 가는 부분이다.
- **서버 스크립트와 유닛 파일이 저장소에 없다.** `mysite-deploy`, `mysite-db-backup`, `mysite-fetch-secrets`, `mysite-notify`, 자원 점검, systemd 유닛·drop-in, Nginx 설정은 서버에만 있다(README와 세션 기록에 설명만 있음). 저장소에 있는 것은 `attack_log_check.py`와 Lambda 코드뿐이다. → **0단계**를 추가했다.

---

## 2. AWS → NHN Cloud 대응표

표시: **그대로**(바꿀 것 없음) / **수정**(같은 방식, 값이나 코드 일부 변경) / **대체**(다른 방식으로 바꿈) / **미지원**(NHN에 같은 기능이 없거나 문서에서 확인 못 함)

| AWS 구성 요소 | NHN Cloud 대응 | 판정 | 메모 |
|---|---|---|---|
| EC2 t4g.micro (ARM) | Instance (x86). 타입 계열 t2/m2/c2/r2/u2/x1 | **대체** | ARM 타입은 문서에서 확인 못 함 **[미확인]**. 가장 작은 타입의 사양·가격도 콘솔에서 확인 필요 |
| Ubuntu 24.04 AMI | 공용 Ubuntu 이미지 | **수정** | 24.04 제공 여부 **[미확인]**: 이미지 목록에서 확인 |
| VPC / 서브넷 / IGW / 라우팅 테이블 | VPC / 서브넷 / 인터넷 게이트웨이 / 라우팅 테이블 | **그대로** | 개념이 거의 같다 |
| 보안 그룹 | 보안 그룹 | **그대로** | 기본: 인바운드 차단, 아웃바운드 허용, stateful. 단일 IP 출발지 제한은 콘솔 가이드에서 확인 필요 **[미확인]** |
| Elastic IP | Floating IP | **그대로** | 연결 여부와 관계없이 만든 순간부터 과금 |
| gp3 8GB 루트 볼륨 | Block Storage (Linux 최소 20GB, HDD/SSD) | **수정** | 루트 볼륨 암호화 옵션 **[미확인]** |
| SSM Session Manager | SSH 키 + 보안 그룹 22번을 내 IP로만 | **대체** | 에이전트 방식 원격 접속은 문서에서 확인 못 함 |
| SSM send-command (배포) | 서버가 직접 당겨 오는 pull 배포 (3-5 참고) | **대체** | NHN Deploy 서비스는 문서 페이지를 열지 못해 **[미확인]** |
| GitHub OIDC → AWS 역할 | 해당 없음 | **미지원** | OIDC·워크로드 연합은 문서에서 찾지 못함. pull 배포로 바꾸면 GitHub에 NHN 자격 증명을 둘 필요가 없다 |
| EC2 역할(임시 자격 증명) | 해당 없음 | **미지원** | 인스턴스에 역할을 붙이는 개념·메타데이터 자격 증명은 문서에서 찾지 못함. 서버가 고정 키를 들고 있어야 한다 |
| SSM Parameter Store | Secure Key Manager(기밀 데이터) | **대체** | 서버 인증은 IP/MAC/클라이언트 인증서. 조회 API에 추가 토큰이 필요한지 **[미확인]** |
| S3 사진 버킷(public-read, `records/*`) | Object Storage 컨테이너(PUBLIC) | **대체** | 공개 범위가 컨테이너 단위. 접두사 단위 공개는 문서에서 확인 못 함 → 사진 전용 컨테이너를 따로 둔다 |
| S3 백업 버킷(비공개, 14일, 삭제 불가) | Object Storage 컨테이너(PRIVATE) + 수명 주기 + (선택) 객체 잠금 | **수정** | S3 자격 증명을 "쓰기만"으로 제한하는 방법은 문서에서 확인 못 함 |
| S3 state 버킷 + `use_lockfile` | Object Storage(S3 호환) 또는 로컬 state | **수정** | Terraform S3 backend로 쓸 수 있는지는 문서에 없음 **[미확인]** |
| boto3 (사진·백업) | boto3 그대로 + `endpoint_url`, 리전 `KR1`, 고정 키 | **수정** | SigV4 지원. 주소 방식 문서 예시는 virtual |
| Lambda + EventBridge (도쿄) | AWS에 그대로 둠 | **그대로** | 복사 범위에서는 바꾸지 않는다(계속 AWS 운영을 감시). 이전한다면 HEALTH_URL만 바꾼다 |
| Terraform `hashicorp/aws` | `nhn-cloud/nhncloud` | **대체** | 인증은 user_name + tenant_id + **API 비밀번호**. import 예시는 블록 스토리지 1개뿐 **[미확인]** |
| CloudShell(키 없이 Terraform 실행) | 해당 없음 | **미지원** | 내 Mac에서 실행하고, API 비밀번호는 환경 변수로만 넘긴다 |
| DuckDNS 도메인 | 그대로 (새 서브도메인 1개 추가) | **그대로** | 4-2 참고 |
| Nginx, certbot, PostgreSQL 18, systemd, ufw, unattended-upgrades | 같은 Ubuntu 위에 다시 설치 | **그대로** | 0단계에서 저장소에 올린 파일로 재현 |
| 서버 안 알림(디스코드) | 그대로 | **그대로** | `alert.env`만 새로 만든다 |
| CloudTrail(감사 로그) | 문서에서 찾지 못함 | **미지원** | **[미확인]** |

---

## 3. 핵심 결정 (검토가 필요한 부분)

### 3-1. SSM 대체: 관리자 접속

- **권장**: SSH 키 인증만 허용 + 보안 그룹 22번은 **내 공인 IP/32 하나만**. ufw도 같은 규칙.
  - `PasswordAuthentication no`, `PermitRootLogin no`. 기본 계정은 `ubuntu`(문서 확인).
  - 개인 키는 Mac의 `~/.ssh/`에만 두고 권한 600. 키 파일에는 암호(passphrase)를 건다.
- **왜**: SSM이 없으니 들어갈 길을 하나는 열어야 한다. 그 길을 "내 키 + 내 IP" 두 조건으로 좁힌다. 22번을 전 세계에 열면 공격 로그의 대부분이 SSH 무차별 대입이 된다.
- **약점**: 집·학원·카페마다 IP가 다르다. 장소를 옮기면 보안 그룹 규칙을 콘솔에서 바꿔야 한다(그때그때 /32 하나만). 작업이 끝나면 규칙을 지우는 습관도 검토.
- **AWS와 다른 점**: SSM은 포트를 하나도 열지 않았다. NHN에서는 포트 하나를 조건부로 여는 것이 최선이다.

### 3-2. GitHub OIDC 대체: 배포

NHN 문서에서 OIDC나 워크로드 연합을 찾지 못했다. 그대로 옮기면 GitHub Secrets에 **유효 기간 없는 고정 키**(User Access Key 또는 SSH 개인 키)를 넣어야 한다. 그리고 SSH로 배포하려면 GitHub 러너 IP 대역 전체에 22번을 열어야 한다.

- **권장: pull 배포** (서버가 직접 가져온다)
  - 서버의 systemd timer가 2분마다 GitHub API로 "main에서 CI가 성공한 가장 최근 커밋"을 조회한다(`GET /repos/{owner}/mysite-backend/actions/runs?branch=main&status=success&per_page=1`의 `head_sha`).
  - 지금 배포된 SHA와 다르면 기존 `mysite-deploy <SHA>`를 그대로 실행한다. SHA 형식 검사, origin/main 조상 확인, flock 검사가 이미 들어 있다.
  - GitHub Actions의 deploy 잡은 "서버가 새 SHA를 반영할 때까지 `/health/db`와 버전 응답을 기다리는" 확인 잡으로 바뀐다.
  - **왜**: 클라우드 자격 증명이 GitHub에 하나도 남지 않는다. 서버로 들어오는 포트도 늘지 않는다. OIDC의 목적("오래 사는 비밀을 CI에 두지 않는다")을 다른 방법으로 지키는 셈이다.
  - **저장소 공개 여부**: 공개면 토큰 없이 조회와 `git fetch`가 된다(비인증 한도 시간당 60회, 2분 간격이면 30회). 비공개여도 되지만 서버에 두 가지가 더 필요하다.
    - 이 저장소의 Actions 읽기 권한만 가진 fine-grained 토큰(유효 기간 설정). 비공개 저장소를 인증 없이 조회하면 404가 온다.
    - `git fetch`용 읽기 전용 deploy key.
    - 둘 다 새어도 코드를 읽는 것까지만 가능하다. CI에 클라우드 키를 두는 것보다 피해 범위가 작다.
    - (토큰에 Contents 읽기까지 주면 HTTPS `git fetch`도 되므로 토큰 하나로 충분하다.)
    - **확인함: 공개 저장소 → 둘 다 필요 없음.**
  - **필요한 코드 변경**: 앱이 지금 커밋 SHA를 알려 주는 곳이 있어야 Actions가 반영됐는지 확인할 수 있다. 예: `/health`에 `version` 필드 추가(배포 스크립트가 환경 변수로 넘김).
  - **단점**: 배포가 최대 2분 늦다. 즉시 배포가 필요하면 서버에서 직접 `mysite-deploy`를 실행한다.
- **대안**(pull 배포가 안 맞을 때): 배포 전용 SSH 키를 GitHub Secrets에 넣는다. 서버의 `authorized_keys`에 `command="/usr/local/bin/mysite-deploy-ssh",restrict`를 걸어 그 키로는 배포 명령 하나만 돌게 한다. 22번을 GitHub 러너 대역에 열어야 하는 문제는 그대로 남는다.

### 3-3. Parameter Store 대체: 비밀 값

- **1안 (권장, 먼저 실험)**: Secure Key Manager(SKM)에 기밀 데이터 5개를 넣는다. 키 저장소의 인증 방법은 **IPv4(서버 Floating IP) + MAC, AND 결합**으로 정한다.
  - `mysite-fetch-secrets`가 시작 전에 `GET https://api-keymanager.nhncloudservice.com/keymanager/v1.3/appkey/{appkey}/secrets/{keyid}`로 받아서 지금과 똑같이 `/run/mysite/backend-secrets.env`(root 600)에 쓴다. 앱 코드는 바뀌지 않는다.
  - **왜**: 이렇게 되면 디스크에 장기 비밀을 두지 않는다. "이 서버라서 읽을 수 있다"는 구조가 EC2 역할과 가장 비슷하다.
  - **[미확인]**:
    - v1.3 조회 API에 IP/MAC 외에 User Access Key 토큰 같은 헤더가 더 필요한지.
    - SKM이 보는 출발지 IP가 Floating IP인지.
    - SKM 요금.
    - 이 셋을 2단계에서 비밀이 아닌 시험 값으로 먼저 확인한다.
- **2안 (1안이 안 될 때)**: `/etc/mysite/backend-secrets.env`(root 600)에 직접 둔다. `alert.env`와 같은 방식이다. 서버 디스크가 털리면 같이 털리지만, AWS에서도 `alert.env`는 이렇게 두고 있었다.
- 어느 쪽이든 fail closed는 유지한다. 비밀을 못 받으면 앱이 뜨지 않아야 한다.

### 3-4. S3 → Object Storage

**자격 증명**
- S3 호환 키는 "API 사용자 + 프로젝트"에 묶인 고정 키다(사용자당 프로젝트마다 최대 3개). 버킷 단위·쓰기 전용 제한은 문서에서 확인 못 함.
- **권장**: 서비스 계정(또는 IAM 계정)을 따로 만들어 Object Storage 역할만 주고, 그 계정으로 S3 키를 발급한다.
  - 역할 이름은 **[미확인]**. 역할 가이드에서 확인한다.
  - 키는 SKM(또는 root 600 파일)에 넣는다.
  - **왜**: 키가 새어도 Object Storage 밖으로 피해가 번지지 않게 하려는 것이다.
- 사진용과 백업용 키를 나눌 수 있는지(서로 다른 계정이면 컨테이너 정책 `X-Container-Write`로 나눌 수 있을 것 같다)는 실험으로 확인한다 **[미확인]**.

**사진 (코드 변경 필요)**
- 사진 전용 컨테이너를 PUBLIC으로 만든다. 접두사 단위 공개가 안 되므로 컨테이너를 사진 전용으로 쓴다.
- CORS는 프런트 출처(`https://ddonni.github.io`)만 허용.
- `storage.py`를 고친다.
  - 업로드: `boto3.client("s3", endpoint_url=..., region_name="KR1", ...)`.
  - 공개 URL: 하드코딩을 없애고 환경 변수 `PHOTO_PUBLIC_BASE`로 만든다.
  - `uploaded_url_prefix()`는 **옛 AWS 주소와 새 NHN 주소를 둘 다** 허용한다. 사본 DB에는 옛 AWS URL이 그대로 들어 있어서, 둘 다 허용해야 기존 사진이 검사에서 떨어지지 않는다.
- 공개 URL 형식은 S3 경로와 Swift 경로(`.../v1/AUTH_{tenant}/{container}/{object}`)가 다르다. 브라우저가 실제로 여는 주소를 1단계에서 확인한다 **[미확인]**.
- **기존 사진**: AWS 버킷의 `records/*`를 NHN 컨테이너로 복사한다(AWS 쪽은 읽기만). 그다음 DB의 URL을 바꾼다.
  - 기존 URL 뒤에는 캐시 무효화용 `?v=2`가 붙어 있다(트러블슈팅 #13). 바꿀 때 주소 앞부분만 바꾸고 쿼리는 유지한다. 브라우저 캐시 때문에 CORS 문제가 다시 숨을 수 있으니 `?v=3`으로 올리는 것도 검토한다.
  - URL 변경은 **DB 덮어쓰기**라서 실행 전에 묻는다. 백업 → 트랜잭션 안에서 `UPDATE` → 행 수 확인 → 커밋 순서.
  - 변경은 NHN 쪽 DB에만 한다. AWS DB는 건드리지 않는다.

**백업**
- 비공개 컨테이너를 만들고 수명 주기 정책으로 14일 뒤 삭제한다.
- 스크립트 변경은 업로드 부분뿐이다. `endpoint_url`, `region_name="KR1"`, 키를 넘긴다.
- 키는 postgres 계정이 읽어야 하므로 백업 유닛에만 `EnvironmentFile=`로 넘긴다. 앱 계정과 공유하지 않는다.
- **AWS와 다른 점**: AWS에서는 서버 권한에 삭제가 없었다. NHN에서 같은 효과를 내려면 **객체 잠금(WORM) 컨테이너**를 검토한다.
  - 잠금 기간 동안 삭제가 막히는지, 수명 주기와 함께 쓸 수 있는지는 **[미확인]**.
  - 객체 잠금은 컨테이너를 만들 때만 켤 수 있고 되돌릴 수 없다. 실험용 컨테이너로 먼저 확인한다.
- **주의(일반 사항, NHN 문서에서는 확인 못 함)**: boto3 1.36부터 기본 체크섬 헤더가 바뀌어 일부 S3 호환 저장소에서 업로드가 실패한다고 알려져 있다. 지금 고정된 1.35.74는 해당이 없다. boto3를 올릴 때는 NHN에 실제로 업로드해 보고 올린다.

### 3-5. ARM(t4g) → x86

- **코드**: 영향 없음. 의존성은 순수 파이썬이거나 x86 휠이 있다(psycopg2-binary 포함).
- **venv**: 복사하면 안 된다. ARM용 바이너리가 들어 있으니 x86 서버에서 `pip install -r requirements.txt`로 새로 만든다.
- **DB 백업**: `pg_dump -Fc`는 아키텍처와 무관한 논리 백업이라 그대로 복원된다. 데이터 디렉터리를 통째로 복사하는 방식은 쓰지 않는다.
- **AMI/이미지**: 아키텍처별로 다르다. Terraform의 이미지 ID도 새로 잡는다.
- **성능·비용**: 같은 1GB급이라도 vCPU 성능과 가격이 다르다. 2단계에서 응답 시간을 측정해 `MEASUREMENTS.md`의 기존 값과 비교한다.

### 3-6. Lambda 헬스체크

- **복사 범위에서는 바꾸지 않는다.** Lambda는 계속 운영 중인 AWS를 본다.
- NHN 사본은 내 Mac에서 같은 Lambda 코드를 HEALTH_URL만 바꿔 직접 실행해 확인한다(표준 라이브러리만 써서 그대로 돈다).
  - 이 파일에는 직접 실행하는 진입점(`if __name__ == "__main__"`)이 없으므로 `lambda_handler`를 불러서 실행한다. 환경 변수는 handler가 불릴 때 읽는다.
    ```bash
    cd mysite-infra/monitor && HEALTH_URL=https://<새 서브도메인>/health/db python3 -c 'import lambda_function as m; print(m.lambda_handler({}, None))'
    ```
  - 성공하면 웹훅을 쓰지 않는다. 3번 모두 실패하면 `DISCORD_WEBHOOK_URL`이 없어서 `KeyError`로 끝난다. 이것도 "실패"라는 신호로 충분하다. 웹훅 URL을 명령에 넣지 않는다(셸 기록에 남음).
- 나중에 이전한다면 바꾸는 것은 환경 변수 HEALTH_URL 하나다(부록 A).

### 3-7. NHN 사본의 주소: 새 서브도메인

- NHN 서버에 새 DuckDNS 서브도메인(예: `mysite-nhn-ddonni.duckdns.org`)을 주고, 그 이름으로 certbot 인증서를 받는다.
- **왜**: 기존 도메인은 운영 서버(AWS)를 가리켜야 한다. 새 이름이면 기존 서비스에 아무 영향 없이 HTTPS까지 똑같이 재현할 수 있다.
- 프런트 확인은 **로컬에서만** `config.js`의 `API_BASE`를 새 주소로 바꿔서 한다. 커밋하지 않는다.
- **확인할 외부 설정**:
  - 로컬 프런트(`http://localhost:...`)에서 NHN 서버를 부르려면 NHN 쪽 `CORS_ORIGINS`에 로컬 출처를 넣어야 한다. NHN 사본에만 넣는다.
  - Google 로그인은 클라이언트의 승인된 출처에 로컬 주소가 있어야 동작한다. 없으면 로그인 확인은 건너뛴다(운영 OAuth 설정은 바꾸지 않는다).
  - 카카오 REST 키에 서버 IP 제한이 걸려 있으면 NHN에서 카카오 검색이 실패한다. 카카오 개발자 콘솔에서 확인한다 **[확인 필요]**.

### 3-8. 데이터: NHN은 사본이다

- 실제 사용자 데이터의 원본은 **AWS DB 하나**이고, 계속 그렇다.
- NHN DB는 최근 백업을 복원한 사본이다. 사용자 요청은 받지 않는다. 여기서는 마음껏 고치고 지워도 된다(그래도 덮어쓰기 전에는 묻는다. 연습도 같은 습관으로).
- 사진 URL 바꾸기(3-4)도 NHN 사본 DB 안에서만 연습한다. 운영 DB의 URL은 그대로다.
- 사본에 쌓인 데이터는 8단계에서 서버와 함께 지운다. 개인 정보가 든 사본이 남지 않게 백업 컨테이너도 같이 지운다.

---

## 4. 단계별 계획

각 단계는 **검증**이 통과해야 다음으로 간다. 명령은 사용자가 직접 실행하고, 결과를 보고 다음으로 간다.

### 0단계. 서버 설정을 저장소로 옮기기 (AWS는 읽기만)

- **할 일**
  - SSM 세션으로 아래 파일 내용을 읽어 `mysite-infra/server/` 아래에 같은 경로 구조로 저장한다.
    - `/usr/local/bin/mysite-*`, `/etc/systemd/system/mysite-*`·`notify-failure@.service`·drop-in, `/etc/nginx/sites-available/mysite`, `52unattended-upgrades-local`, sshd/ufw 설정 요약.
  - 비밀이 들어 있는 파일(`backend.env`, `alert.env`, YTMUSIC 인증 파일, 인증서·키)은 **경로와 키 이름만** 적은 `*.example`로 대신한다.
  - 읽기 명령은 `cat`·`systemctl cat`만 쓴다.
- **왜**: NHN 서버를 "기억"이 아니라 파일로 재현하기 위해서다. 다음 이전이나 재구축 때도 쓴다.
- **검증**
  - `git diff`에 비밀 값이 없다(`grep -nE 'discord.com/api/webhooks|sk-ant-|postgresql://[^:]+:[^@]+@'` 결과 0줄).
  - AWS 서버에서 `git status`가 아니라 `systemctl is-active mysite-backend`가 그대로 active다. 아무것도 바꾸지 않았다는 확인이다.
- **되돌리기**: 커밋 전이면 파일을 지운다. 커밋 후면 `git revert`. AWS에는 바뀐 것이 없다.

### 1단계. 인스턴스·VPC·보안 그룹 수동 생성, 접속

- **할 일 (콘솔)**
  1. 리전 KR1(판교)을 고른다(결정함). 문서 예시가 대부분 KR1이라서다.
  2. VPC를 만든다(예: 10.10.0.0/24). AWS와 겹치지 않는 대역으로 해야 나중에 헷갈리지 않는다.
  3. 서브넷을 만든다(/28). 인터넷 게이트웨이를 만들고 라우팅 테이블에 `0.0.0.0/0 → IGW`를 넣는다.
  4. 보안 그룹 `mysite-web`: 인바운드 80, 443(0.0.0.0/0), 22(**내 IP/32**).
  5. 키 페어는 Mac에서 만들고 공개 키만 import한다. 개인 키가 NHN을 거치지 않게 하려는 것이다. ed25519는 가져오기가 실패해서 `ssh-keygen -t rsa -b 4096 -f ~/.ssh/nhn_mysite_rsa`로 만들었다(콘솔 이름 `mysite-key`).
  6. 인스턴스: Ubuntu 24.04(없으면 22.04, 다른 점에 기록), 가장 작은 1GB 이상 타입, 루트 20GB SSD.
  7. Floating IP를 만들어 연결한다.
- **문서·콘솔에서 먼저 확인할 것**: ARM 타입 유무, 최소 타입 사양·월 요금, Ubuntu 24.04, 보안 그룹의 /32 지정, 루트 볼륨 암호화 옵션, 중지 시 과금, Floating IP 요금.
- **검증**
  - `ssh -i ~/.ssh/nhn_mysite_rsa ubuntu@<FloatingIP>` 접속 성공.
  - 다른 IP(휴대폰 핫스팟)에서는 22번 연결이 타임아웃.
  - `uname -m`이 `x86_64`.
- **결과 (2026-12-28)**: `x86_64`, Ubuntu 24.04, 메모리 1GB, 디스크 20GB. SSH 키 로그인 성공, 서버는 `publickey`만 받음. 다른 IP에서 22번 시간 초과 확인은 남음.
- **되돌리기**: 인스턴스·Floating IP·보안 그룹·VPC 삭제(NHN만, 삭제 전에 묻는다). 블록 스토리지는 인스턴스를 지워도 남으므로 따로 지운다.

### 2단계. 서버 구성 (Python, Nginx, PostgreSQL 18, systemd)

- **할 일**
  - 시간대 Asia/Seoul, swap 1GB(swappiness 10), unattended-upgrades + 04:00 재부팅.
  - ufw: 80/443 + 22(내 IP).
  - sshd: 비밀번호 로그인 끄기, root 로그인 끄기.
  - PGDG 저장소로 PostgreSQL 18 설치, 127.0.0.1만 listen, `mysite` 역할(일반 계정), scram.
  - `mysite` 시스템 계정(nologin). 코드는 `/opt/mysite-backend`(root 소유). venv는 **새로** 만든다(3-5).
  - 0단계 파일로 systemd 유닛·drop-in·Nginx 설정을 복원한다. 이때 서버 이름은 새 서브도메인으로 바꾼다.
  - DuckDNS에 새 서브도메인을 만들어 Floating IP를 가리키게 한다(새 이름이라 기존 서비스와 무관).
  - certbot `--nginx --redirect`.
  - SKM 실험(3-3): 시험용 기밀 데이터 1개를 IP+MAC 인증으로 조회한다. 성공하면 실제 비밀 5개를 넣고 `mysite-fetch-secrets`를 SKM용으로 바꾼다.
  - `alert.env`와 YTMUSIC 인증 파일은 직접 만든다(root 600). 값은 채팅에 붙이지 않는다.
- **검증**
  - `systemctl is-active mysite-backend nginx postgresql` 모두 active.
  - `curl -s https://<새 서브도메인>/health/db` → 200.
  - `sudo systemctl restart mysite-backend` 후에도 200. 비밀을 실제로 받아서 떴다는 확인이다(원칙 4).
  - `sudo ss -ltnp`에서 5432는 127.0.0.1에서만 열려 있다.
  - 보안 헤더(`curl -sI`), 공격 경로 404, `server_tokens off`를 확인한다.
  - `sudo systemctl start notify-failure@test.service`로 디스코드 알림이 오는지 본다.
  - 테스트 실패 유도: SKM 인증을 일부러 틀리게 해 앱이 **뜨지 않는지**(fail closed) 확인하고 원상 복구.
- **되돌리기**: 인스턴스 스냅숏/이미지를 1단계 직후에 떠 두고 그 상태로 되돌린다. 최악의 경우 인스턴스를 다시 만든다. AWS와 무관하다.

### 3단계. 최신 백업 복원, 행 수 비교

- **할 일**
  1. AWS 백업 버킷의 최신 `.dump`를 내 Mac으로 내려받는다(읽기만). 그다음 `scp`로 NHN 서버에 올린다.
  2. `sudo -u postgres pg_restore --no-owner --role=mysite -d mysite <파일>`.
     - `--no-owner --role`은 소유자를 새 서버의 `mysite` 역할로 맞추기 위해서다.
     - 복원 대상은 **비어 있는 새 DB**라 덮어쓰기가 아니다.
  3. 앱을 재시작한다. alembic이 "최신"이라고 보고 아무것도 하지 않아야 정상이다.
- **검증**
  - 테이블별 행 수를 양쪽에서 같은 쿼리로 뽑아 비교한다.
    - AWS는 같은 날짜 백업을 다시 복원한 `mysite_restore_test`에서 센다. **운영 DB에 쿼리를 날리지 않는다.**
  - `SELECT version_num FROM alembic_version`이 같다.
  - 브라우저 로컬에서 `API_BASE`만 새 서브도메인으로 바꿔 내 방이 열리는지 본다. 커밋하지 않는다.
  - 사진은 아직 AWS URL이라 그대로 보여야 한다.
- **되돌리기**: `dropdb mysite && createdb -O mysite mysite` 후 다시 복원(NHN의 시험 DB라 덮어써도 되지만, 그래도 묻고 한다).

### 4단계. 사진·백업을 Object Storage로

- **할 일**
  - 서비스 계정 + Object Storage 역할을 만들고 S3 키를 발급한다. 키는 SKM(또는 root 600 파일)에만 둔다.
  - 컨테이너 2개를 만든다. 백업 컨테이너는 객체 잠금 실험(3-4)을 먼저 한다. 실험용 잠금 컨테이너는 **잠금 기간 1일**로 만든다(8단계에서 지울 수 있게).
    - `mysite-photos`: PUBLIC, CORS = 프런트 출처.
    - `mysite-backups`: PRIVATE, 수명 주기 14일.
  - `storage.py` 수정(3-4)은 **backend 브랜치에서** 한다. 테스트를 추가한다.
    - 새 URL 생성.
    - 옛 URL·새 URL 모두 검사 통과.
    - 다른 도메인 URL은 거부.
    - **환경 변수가 없으면 지금과 똑같이 AWS로 동작**하게 짠다. 그래야 main에 머지해도 AWS 운영이 바뀌지 않는다.
  - NHN 서버에서 이 브랜치를 쓰는 방법은 둘이다. (가) main에 머지한다. AWS에 자동 배포되지만 동작은 그대로다. **머지 전에 묻는다.** (나) 머지하지 않고 NHN 서버만 브랜치 커밋으로 `checkout`한다. 이 경우 5단계 pull 배포가 main으로 되돌리므로, 5단계 전에 (가)를 할지 정한다.
  - `mysite-db-backup`의 업로드 부분을 수정한다.
  - AWS 사진을 NHN으로 복사한다. Mac에서 `aws s3 sync`(읽기)로 받은 뒤 NHN 엔드포인트로 올린다.
- **검증**
  - 새 서버에서 사진을 업로드하고, 응답 URL을 **브라우저 시크릿 창**에서 연다.
  - 프런트(로컬)에서 그 이미지가 보이는지 확인한다. CORS 오류가 없어야 한다.
  - `sudo systemctl start mysite-db-backup.service` → 디스코드 실패 알림 없음, 컨테이너에 파일 생성.
  - 그 파일을 다시 받아 `pg_restore`로 시험 DB에 복원하고 행 수를 비교한다. **백업은 복원해 봐야 백업이다.**
  - 다음 날 03:30 timer 실행 결과도 확인한다(`systemctl list-timers`, `journalctl -u mysite-db-backup`).
  - (잠금을 켰다면) 서버 키로 백업 삭제를 시도해 막히는지 본다.
- **되돌리기**: 코드는 브랜치라 머지하지 않으면 끝이다. 백업 스크립트는 0단계 원본으로 되돌린다. 컨테이너 삭제는 묻고 한다(잠금 컨테이너는 기간 동안 지울 수 없을 수 있다).

### 5단계. GitHub Actions 배포 연결

- **할 일 (3-2 권장안 기준)**
  - 서버만 바꾼다: `mysite-pull-deploy.timer`(2분)와 `.service`를 만든다. 이 서비스가 성공한 CI의 SHA를 조회해 기존 `mysite-deploy`를 호출한다. 실패하면 `OnFailure=` 알림을 보낸다.
  - **ci.yml은 바꾸지 않는다.** AWS용 deploy 잡은 그대로 돌고, NHN 사본은 같은 CI 결과를 보고 스스로 따라간다. 복사 범위에서는 이게 가장 단순하고 운영에 영향이 없다.
  - (선택) Actions에서 NHN 반영까지 확인하는 잡은 이전할 때 추가한다(부록 A).
- **검증**
  - 다음에 main에 평소대로 커밋이 들어갈 때 본다. 일부러 커밋을 만들지 않는다.
  - AWS: 기존 deploy 잡 성공 + `/health/db` 200 (평소와 같음).
  - NHN: 2분 안에 `git -C /opt/mysite-backend rev-parse HEAD`가 새 커밋이 된다. `sudo journalctl -u mysite-pull-deploy`에 기록이 남는다.
  - 테스트가 실패한 커밋은 runs API에 `success`로 나오지 않는다는 것을 API 응답으로 확인한다(이전 실패 실행 기록으로).
- **되돌리기**: timer를 `disable --now`. 저장소 변경은 없다.

### 6단계. 사본 지켜보기 (헬스체크, 무인 동작)

- **할 일**
  - 2~3일 그대로 둔다. 사람이 손대지 않아도 운영 서버처럼 도는지 본다.
    - 03:30 백업, 04:00 자동 재부팅 후 복구, 10분 자원·공격 점검.
  - 하루 몇 번 Mac에서 Lambda 코드로 NHN 사본의 `/health/db`를 확인한다(3-6).
  - 로컬 프런트를 NHN 주소에 붙여 기능을 확인한다(3-7). 기록 추가, 사진 업로드, 방 입장(WebSocket).
  - 응답 시간을 AWS와 같은 명령으로 재서 `MEASUREMENTS.md`에 나란히 적는다.
- **검증**
  - `systemctl list-timers`에 세 timer의 마지막 실행 시각이 있고, `journalctl`에 실패가 없다.
  - 재부팅 다음 아침 `uptime`이 짧고 `/health/db`가 200.
  - 로컬 프런트에서 위 기능이 된다.
  - 운영 사이트(AWS)는 그동안 아무 변화가 없다. AWS 접근 로그와 배포 기록이 평소와 같다.
- **되돌리기**: 바꾸는 것이 없다.

> 전환(`API_BASE`, HEALTH_URL, 최종 덤프)은 이 계획에서 하지 않는다. 나중에 할 경우의 순서는 부록 A.

### 7단계. Terraform (`nhn-cloud/nhncloud`)

- **할 일**
  - `terraform-nhn/`(기존 `terraform/`과 분리)에 provider·VPC·서브넷·라우팅·IGW·보안 그룹·키 페어·인스턴스·Floating IP를 적는다.
  - 손으로 만든 자원을 `import` 블록으로 가져온다.
  - 인증: `user_name`, `tenant_id`, `auth_url`은 변수로 받는다. API 비밀번호는 **환경 변수로만** 넘기고 `.tfvars`에 쓰지 않는다.
  - provider가 어떤 환경 변수를 읽는지는 레지스트리 문서에서 확인한다 **[미확인]**.
  - state:
    - 1순위: NHN Object Storage에 S3 backend(`endpoints.s3`, `skip_*` 옵션)로 둔다. `use_lockfile`이 동작하는지 실험한다 **[미확인]**.
    - 실패하면 로컬 state를 쓰고 암호화된 백업을 둔다.
  - 핵심 자원에 `prevent_destroy`를 건다.
- **검증**
  - `terraform plan`이 **No changes**.
  - 인스턴스에 `-/+`(교체)가 보이면 apply하지 않는다.
  - import가 안 되는 자원은 목록으로 남기고 손 관리로 둔다(다른 점에 기록).
- **되돌리기**: state에서 `terraform state rm`(실제 자원은 그대로). apply는 하지 않으므로 자원 변화는 없다.

### 8단계. NHN 자원 지우기와 요금 확인

- **먼저 남길 것**
  - 이 문서의 "AWS와 다른 점"과 측정값.
  - NHN 요금 내역(콘솔 화면 숫자). 이전을 다시 검토할 때 근거가 된다.
  - Terraform 코드(`terraform-nhn/`)와 서버 설정 변경분은 저장소에 남는다. state에 비밀이 없는지 확인하고 로컬 state는 지운다.
- **할 일 (지우기 전에 묻는다)**
  - 7단계를 했다면 `prevent_destroy`를 풀고 `terraform destroy`로 지운다. 무엇이 지워지는지 plan으로 먼저 본다. Terraform 밖에서 만든 것은 콘솔에서 지운다.
  - 지울 것: 인스턴스, **블록 스토리지(인스턴스를 지워도 남음)**, Floating IP, 스냅숏/이미지, 컨테이너(사본 DB 백업·사진), SKM 키 저장소, S3 자격 증명·서비스 계정·API 비밀번호, 보안 그룹, VPC.
  - 실험용 DuckDNS 서브도메인을 지운다. 버린 IP를 가리키는 이름이 남지 않게.
  - Mac의 NHN용 SSH 키와 내려받은 사본 덤프 파일을 지운다.
  - 객체 잠금을 켠 컨테이너는 잠금 기간이 끝날 때까지 못 지울 수 있다. 그래서 4단계 잠금 실험은 **기간 1일**로 한다.
- **검증**
  - 콘솔의 각 서비스 목록이 비어 있다.
  - 다음 날 요금 화면에서 일일 사용량이 더 늘지 않는다.
  - 운영 사이트(AWS)는 처음과 같다.
- **되돌리기**: 지운 것은 되돌릴 수 없다. 다시 필요하면 Terraform 코드와 `server/`로 새로 만든다. 그게 이 실험의 결과물이다.

---

## 5. 아직 확인하지 못한 것 (진행 전에 확인)

조사 범위: docs.nhncloud.com의 Instance, VPC, 보안 그룹, Floating IP, Block Storage, Image, Object Storage(S3 API, 콘솔, API, ACL, 컨테이너 정책), Secure Key Manager(개요, 시작하기, API v1.3, 승인, 키 회전), API 인증(인증 방식 개요, IaaS 토큰, User Access Key, S3 자격 증명), 콘솔 가이드, Terraform 가이드. 2026-12-23 기준.

읽지 못한 페이지(오류 페이지로 이동): Deploy 서비스 개요, Object Storage 개요(요금), SKM 콘솔 가이드, Terraform 레지스트리(자바스크립트 페이지라 본문 없음).

| 항목 | 어디서 확인 | 영향 |
|---|---|---|
| ARM 타입 유무 | 콘솔 인스턴스 생성 화면 | 1단계 |
| ~~최소 타입 사양·요금~~ | **확인함(2026-12-23)**: t2.c1m1(1 vCPU) 시간당 24원. 아래 "요금" 참고 | |
| ~~Ubuntu 24.04 이미지~~ | **확인함(2026-12-23)**: KR1 이미지 목록에 있음 | |
| ~~보안 그룹 /32 지정~~ | **확인함(2026-12-23)**: /32 지정 가능, 새 보안 그룹의 아웃바운드는 기본 전체 허용 | |
| 루트 볼륨 암호화, 중지 시 과금 | 콘솔, 요금 정책 페이지 | 1단계 |
| SKM 조회 시 추가 인증 헤더, IP 인증이 Floating IP 기준인지, 요금 | 실험 + SKM API 문서 | 2단계 |
| Object Storage 역할 이름, 키 권한 범위 | 역할 가이드 | 4단계 |
| 공개 객체 URL 형식(S3 경로 vs Swift 경로) | 실험 | 4단계 |
| 객체 잠금 중 삭제 차단, 수명 주기와 병용 | 실험용 컨테이너 | 4단계 |
| 카카오 REST 키 IP 제한 | 카카오 개발자 콘솔 | 6단계 |
| Terraform provider 환경 변수, import 지원, S3 backend + lockfile | 레지스트리 문서, 실험 | 7단계 |
| 감사 로그 서비스 | 콘솔 가이드 후반부 | 운영 |
| ~~전체 월 비용~~ | **확인함**: 아래 "요금" | |
| 중지 상태의 인스턴스 요금, 트래픽 요금 | 요금 정책 페이지 | 1단계 |

---

### 요금 (2026-12-23 콘솔에서 확인, KR1, VAT 별도 여부 미확인)

| 항목 | 시간당 | 한 달(730시간) | 언제부터 언제까지 과금 |
|---|---|---|---|
| 인스턴스 t2.c1m1 (1 vCPU) | 24원 | 약 17,520원 | 켜 둔 시간. 중지해도 "중지 요금 정책"이 붙는다(금액 미확인) |
| Floating IP 1개 | 5.6원 | 약 4,090원 | **만든 순간부터 지울 때까지** (연결 여부와 무관) |
| 블록 스토리지 SSD 20GB (10GB당 1.6원) | 3.2원 | 약 2,340원 | **만든 순간부터 지울 때까지** (인스턴스를 지워도 남음) |
| 합계 | 32.8원 | **약 23,900원** | |

- AWS는 월 약 $12(+VAT). 같은 구성으로 상시 운영하면 NHN이 조금 더 비싸다. 트래픽·Object Storage·SKM 요금은 아직 넣지 않았다.
- 이 실험은 쓴 만큼만 낸다: 1주(168시간)면 약 5,500원, 2주면 약 11,000원.
- t2는 "저비용" 계열이다. AWS T4g의 CPU 크레딧처럼 성능 제한이 있는지는 **[미확인]**.

## 6. AWS와 다른 점

진행하면서 계속 채운다. 업무와 포트폴리오에서 쓰기 위한 기록이다.

| 주제 | AWS | NHN Cloud | 느낀 점 / 대응 |
|---|---|---|---|
| 서버 접속 | SSM: 포트 0개, IAM으로 통제 | SSM 같은 서비스 찾지 못함 → SSH 22번을 내 IP에만 | 열린 포트가 생긴다. 키 + IP 두 조건으로 좁힘 |
| 서버 권한 | 인스턴스 역할 → 임시 자격 증명, 서버에 키 없음 | 인스턴스 역할 개념 찾지 못함. S3 키·User Access Key는 유효 기간 없는 고정 키 | 키를 둘 곳(SKM)과 범위(전용 계정)로 보완 |
| CI 자격 증명 | GitHub OIDC → 역할(키 없음) | 연합 기능 찾지 못함 | push 대신 pull 배포로 CI에 자격 증명을 두지 않음 |
| 비밀 저장 | Parameter Store, IAM 경로 단위 권한 | SKM, 클라이언트 IP/MAC/인증서로 인증 | "누가"(IAM)가 아니라 "어디서"(IP/MAC)로 인증하는 모델 |
| API 인증 | IAM 사용자/역할 하나로 통일 | User Access Key, IaaS 토큰(API 비밀번호 별도), Appkey, S3 자격 증명이 서비스마다 다름 | 서비스마다 어떤 인증을 받는지 먼저 확인해야 함 |
| 오브젝트 공개 범위 | 버킷 정책으로 `records/*` 접두사만 공개 | 컨테이너 단위 PUBLIC/PRIVATE | 공개용 컨테이너를 따로 둠 |
| 오브젝트 API | S3 | Swift 기반 + S3 호환 API(SigV4) | 엔드포인트·리전 이름(KR1)만 바꾸면 boto3 그대로 |
| 서버 CPU | ARM(t4g, Graviton) | x86 (ARM 확인 못 함) | 코드 영향 없음, venv 재생성 |
| 최소 디스크 | 8GB | Linux 20GB | |
| VPC 생성 시 자동 생성 | 메인 라우팅 테이블, VPC마다 default 보안 그룹 | 기본 라우팅 테이블만. 보안 그룹은 새로 생기지 않음(기존 default 하나뿐) | 서브넷은 둘 다 자동으로 안 생김. default 보안 그룹은 어느 쪽이든 서버에 쓰지 않는다 |
| 서브넷 예약 IP | /28(16개) 중 5개 예약 → 11개 | /28 중 **12개 사용 가능** → 4개 예약 | 서브넷 생성 화면에서 라우팅 테이블을 바로 고를 수 있음 |
| 키 페어 가져오기 | ed25519 공개 키 가져오기 가능 | **ed25519 공개 키 가져오기 실패** → RSA 4096으로 성공(2026-12-23). 오류 문구는 기록 못 함 | Mac에서 만들어 공개 키만 올림(개인 키는 클라우드를 거치지 않음) |
| 이미지 선택 | | 콘솔에서 이미지 선택이 초기화돼 Debian으로 만들어졌고, 키·사용자(`ubuntu`)가 맞는데 `Permission denied (publickey)` (2026-12-28) | 설정이 맞는데 안 되면 **실제로 만들어진 값**(인스턴스 상세의 이미지)을 본다. Debian 기본 사용자는 `debian` |
| 요금 표시 | 시간당 달러 (t4g.micro 등) | 시간당 원화 (t2.c1m1 24원 등) | 둘 다 Floating IP(공인 IPv4)·디스크는 켜 둔 시간이 아니라 존재하는 시간에 과금 |
| Terraform 실행 | CloudShell(키 없이) | 로컬 + API 비밀번호 | 비밀번호를 환경 변수로만 |
| 리전 | 서울 1곳 사용 | 판교(KR1)·평촌(KR2)·광주·도쿄 | |

---

## 부록 A. 나중에 실제로 이전한다면

복사 실험에서는 하지 않는다. NHN 요금과 운영 경험을 보고 이전을 결정할 때 쓰는 메모다.

- **전환 스위치는 `API_BASE` 한 줄**(Render → EC2 때와 같음).
  - 기존 도메인의 A 레코드를 바꾸면 DNS 전파 시간 동안 두 서버가 섞인다.
  - certbot HTTP-01은 DNS가 넘어온 뒤에야 인증서를 받을 수 있다. 그 사이 HSTS 때문에 HTTPS 오류가 사용자에게 보인다.
  - `API_BASE` 방식이면 롤백 스위치가 GitHub에 있다.
- **전환 당일 순서 (항목마다 묻는다)**
  1. 사람이 적은 시간을 고른다.
  2. AWS에서 최종 `pg_dump -Fc` → NHN DB에 덮어쓰기 → 행 수 비교.
  3. NHN DB의 사진 URL 변경.
  4. `API_BASE` 변경.
  5. Lambda HEALTH_URL을 NHN 주소로 변경 → 테스트 실행으로 새 URL과 200 확인.
- 데이터를 잃을 수 있는 구간은 `CUTOVER.md`와 같다. 롤백은 `API_BASE`와 HEALTH_URL을 되돌리고, NHN에 쌓인 데이터는 역방향 덤프로 AWS에 넣는다.
- ci.yml에 NHN 반영 확인 잡 추가, AWS deploy 잡은 AWS 정리 때 제거.
- **AWS 정리**(전환 후 2주 무장애, NHN 백업 14개, 복원 훈련 후): EC2 중지 → 관찰 → 스냅숏 → 종료, Elastic IP, 버킷(사진 → 백업 → state), IAM 역할과 GitHub Secrets, `terraform/` 정리. **Lambda·EventBridge(도쿄)는 남긴다.** 각 항목을 묻고 하나씩.
- 잃는 것: SSM·OIDC·인스턴스 역할 덕분에 서버와 CI에 장기 키가 없던 구조. NHN에서는 고정 키를 SKM 등으로 보완해야 한다(6장).

---
