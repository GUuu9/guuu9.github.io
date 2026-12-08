<!-- version: v2.0.0 -->
# Docker로 원격 개발 환경 실행

[Linux 원격 접속 서버](./01-linux-server.md)를 먼저 구성합니다. 프로젝트별로 `/code/proj/<프로젝트>-<호스트포트>` 폴더와 같은 이름의 컨테이너를 만들고, 로컬 PC는 Remote-SSH로 호스트에 접속합니다. Docker 관리 권한이 있는 계정은 Dev Containers로 실행 중인 컨테이너에 연결할 수 있습니다. 컨테이너에 직접 SSH로 접속하려면 생성 시 SSH 포트를 공개하고 컨테이너에서 SSH를 시작합니다. 이 문서는 Dockerfile·Compose 없이 Docker CLI를 사용하는 흐름입니다.

## 1. Docker Engine 설치

앞의 [Ubuntu 원격 접속 서버 안내](./01-linux-server.md)에서 최소 설치, 일반 사용자·SSH 키, UFW와 원격 접속을 먼저 완료합니다. 그 후 서버의 관리자 권한이 있는 SSH 세션에서 Ubuntu 버전과 CPU 아키텍처를 확인합니다. 아래 절차는 Docker 공식 apt 저장소를 등록합니다. Docker가 이미 있거나 다른 컨테이너 런타임이 설치되어 있으면 패키지·컨테이너·이미지·볼륨을 먼저 확인하고 백업한 뒤 공식 [충돌 패키지 안내](https://docs.docker.com/engine/install/ubuntu/#uninstall-old-versions)를 따릅니다.

```bash
# SSH 접속한 Ubuntu 서버에서 실행
cat /etc/os-release
dpkg --print-architecture
dpkg -l docker.io docker-compose docker-compose-v2 docker-doc docker-buildx podman-docker containerd runc
```

Docker 저장소의 서명 키와 apt 소스를 등록합니다.

```bash
# SSH 접속한 Ubuntu 서버에서 관리자 권한으로 실행
sudo apt update
sudo apt install ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt update
```

이 가이드는 Dockerfile·Compose를 사용하지 않으므로 Docker Engine과 CLI만 설치합니다.

```bash
sudo apt install docker-ce docker-ce-cli containerd.io
```

설치 후:

```bash
# Linux 서버에서 관리자 권한으로 실행
sudo systemctl enable --now docker
sudo systemctl status docker --no-pager
sudo docker version
sudo docker run --rm hello-world
```

`hello-world` 완료 메시지까지 확인하면 설치가 끝났습니다. 일반 개발 계정에 `docker` 그룹을 부여하면 호스트 관리자 권한에 가까운 접근을 허용합니다. 기본은 `sudo docker`를 사용하며, 사용자 권한 분리가 필요하면 rootless Docker를 검토합니다. Docker 데몬 TCP 포트는 외부에 공개하지 않습니다. 개발 앱 포트는 호스트 `127.0.0.1`에만 연결하고 SSH 터널을 사용합니다. [Docker 방화벽 제한](https://docs.docker.com/engine/install/ubuntu/#firewall-limitations)

## 2. 서버 프로젝트 경로 준비

[1단계](./01-linux-server.md)에서 준비한 `/code/proj` 아래에 프로젝트와 호스트 포트로 이름을 정합니다. 별도 디스크를 사용한다면 `findmnt --mountpoint /code`로 확인하고, 아래 예시의 `dev-user`를 실제 작업자 계정으로 바꿉니다. 기존 폴더는 소유권과 권한을 확인해 재사용합니다.

```bash
# Ubuntu 서버 관리자
if [ ! -d /code/proj/sample-4000 ]; then
  sudo install -d -o dev-user -g "$(id -gn dev-user)" -m 0750 /code/proj/sample-4000
fi
ls -ld /code/proj/sample-4000
```

마운트할 파일의 권한은 호스트에서 관리합니다. 접근이 막히면 `namei -l`과 `stat -c '%U:%G %a %n'`으로 문제 경로를 찾고, 소유자가 잘못된 개인 파일이나 폴더만 교정합니다. 공유 폴더는 프로젝트 그룹 권한을 유지합니다. [프로젝트 폴더 접근 권한](./01-linux-server.md#프로젝트-폴더-접근-권한)

## 3. 프로젝트·포트·개발 컨테이너 준비

서버에서 `sudo docker ps -a`로 이름 중복을 확인합니다. 포트를 공개할 경우 `ss -ltn`과 `sudo docker ps`로 호스트 포트가 비어 있는지 확인합니다. 컨테이너에는 프로젝트가 지정한 런타임과 SDK 버전을 설치합니다. [Tools 안내](../01.Tools/README.md)

### 대화형 스크립트로 생성

두 스크립트는 Docker를 관리할 수 있는 SSH 계정에서 `bash ./스크립트명.sh`로 실행합니다. 스크립트 내부에서 Docker 명령에만 `sudo`를 사용하므로 스크립트 전체에는 `sudo`를 붙이지 않습니다. 그래야 내보낸 아카이브가 SSH 계정 소유로 저장됩니다.

```bash
whoami
stat -c '%U:%G %a %n' ./create-dev-container.sh ./export-container-image.sh
```

다른 계정이 복사해 읽기 권한이 없다면, 아래의 `server-admin`을 실제 Docker 관리자 계정으로 바꿔 스크립트 파일만 교정합니다. 한 파일만 복사했다면 그 파일만 지정합니다.

```bash
sudo chown "server-admin:$(id -gn server-admin)" ./create-dev-container.sh ./export-container-image.sh
# 해당 계정으로 다시 접속한 뒤 실행
chmod u+r ./create-dev-container.sh ./export-container-image.sh
```

`bash`로 실행할 때는 읽기 권한으로 충분합니다. `./create-dev-container.sh`처럼 직접 실행하려면 파일 소유자가 `chmod u+x`도 적용합니다.

[create-dev-container.sh](./create-dev-container.sh)를 Ubuntu 서버에 복사하고 Docker를 관리하는 계정으로 실행합니다. 이미지(기본값 `ubuntu:24.04`), 컨테이너 이름, 포트 공개, 기존 서버 폴더의 마운트, 컨테이너 작업 경로와 실행 UID·GID를 선택합니다. 직접 SSH 공개를 선택하면 `0.0.0.0:<호스트포트>:22`로 연결합니다. 생성 전에 출력된 명령과 마운트 경로를 확인합니다.

```bash
bash ./create-dev-container.sh
```

포트나 마운트를 사용하지 않으면 해당 질문에서 Enter를 누릅니다. 마운트할 폴더는 먼저 만들고 호스트 작업자의 권한을 확인합니다. 스크립트는 Bash가 들어 있는 개발 이미지에 맞춰 백그라운드 셸을 실행합니다.

#### 입력 항목별 예시

아래 표는 Ubuntu 개발 이미지에 호스트 프로젝트 폴더를 연결하고, 호스트 포트 `4000`을 컨테이너의 SSH 포트 `22`으로 전달하는 예입니다.

| 프롬프트 | 입력 예시 | 적용되는 설정 |
| :--- | :--- | :--- |
| 이미지 | `ubuntu:24.04` 또는 Enter | Enter의 기본값은 `ubuntu:24.04`입니다. 직접 지정할 때는 Bash가 들어 있는 이미지의 이름과 태그를 입력합니다. 아카이브를 인자로 넘겼다면 아래 수신 절차의 이미지 선택을 따릅니다. |
| 컨테이너 이름 | `sample-4000` | 영문자 또는 숫자로 시작하고 영문자·숫자·점·밑줄·하이픈을 사용합니다. 중지된 컨테이너의 이름도 사용할 수 없으므로 `sudo docker ps -a`로 확인합니다. |
| 직접 SSH 포트를 공개할까요? | `y` | 컨테이너에 직접 SSH로 접속할 때 선택합니다. Enter 또는 `n`을 입력하면 호스트 포트 질문을 생략합니다. |
| 호스트 포트 | `4000` | 서버에서 사용 가능한 포트를 `1`~`65535` 사이에서 선택합니다. 이 예는 `0.0.0.0:4000:22`를 사용합니다. 컨테이너마다 호스트 포트를 다르게 지정합니다. |
| 호스트 디렉터리를 마운트할까요? | `y` | 서버 파일을 컨테이너에서 함께 사용합니다. Enter 또는 `n`을 입력하면 아래 두 경로 질문이 생략됩니다. |
| 서버의 기존 디렉터리 | `/code/proj/sample-4000` | 서버에 미리 만든 폴더의 절대 경로를 입력합니다. 접속하는 개인 PC의 경로는 사용할 수 없습니다. |
| 컨테이너 경로 | `/home/sample-4000` 또는 Enter | 컨테이너에서 호스트 폴더가 보이는 위치입니다. Enter는 `/home/<컨테이너 이름>`을 선택합니다. |
| 컨테이너 작업 디렉터리 | Enter | 마운트했다면 마운트 경로, 생략했다면 이미지의 기본 작업 디렉터리에서 셸이 시작됩니다. 별도 경로를 쓸 때는 컨테이너 내부의 절대 경로를 입력합니다. |
| 실행 사용자 | `1000:1000` 또는 Enter | 예시 숫자는 `id -u dev-user`와 `id -g dev-user`로 확인한 실제 값으로 바꿉니다. Enter는 이미지 기본 사용자를 유지합니다. |
| 위 명령으로 생성할까요? | `y` | 출력된 명령의 이미지·포트·경로를 확인한 후 `y`로 실행합니다. Enter 또는 `n`을 입력하면 컨테이너를 생성하지 않습니다. |

포트와 마운트가 모두 필요 없는 실습이라면 이미지에 Enter, 이름에 `sample-local`을 입력합니다. 포트·마운트·작업 디렉터리·사용자 질문에는 Enter를 누르고 마지막에 `y`를 입력합니다.

## 4. SSH 접속과 컨테이너 작업

- **일반 작업자**는 Remote-SSH로 호스트의 `/code/proj/sample-4000`을 열어 편집합니다. 컨테이너 셸이 필요한 경우 관리자가 호스트의 SSH 세션에서 `sudo docker exec -it sample-4000 bash`를 실행합니다.
- **Docker를 직접 관리할 권한이 있는 관리자**는 SSH 세션에서 `docker ps`가 sudo 없이 동작하는 경우 Remote-SSH 창의 **Dev Containers: Attach to Running Container...**로 `sample-4000`을 선택하고 `/home/sample-4000`을 엽니다. 이 명령이 실패하면 관리자 셸에서 `sudo docker exec`를 사용합니다. [VS Code 공식 안내](https://code.visualstudio.com/docs/devcontainers/attach-container)

SSH 인증은 Linux 호스트에서 처리합니다. 이 방식은 컨테이너에 `openssh-server`나 별도 SSH 포트를 요구하지 않습니다.

### 특정 사용자로 컨테이너 실행

실행 사용자 질문에서 Enter를 누르면 이미지의 기본 사용자로 시작합니다. 기본 이미지인 `ubuntu:24.04`를 새로 실행하면 `root`(UID 0)입니다. 다른 이미지는 이미지에 설정된 사용자를 따르며, 이 기준은 내려받은 이미지와 아카이브에서 불러온 이미지에 동일하게 적용됩니다. 실제 사용자는 `sudo docker exec sample-4000 id`로 확인합니다. 컨테이너 직접 SSH에서 로그인하는 계정은 `sshd`에 등록한 작업자 계정입니다.

bind mount에 파일을 쓰는 작업자는 생성 스크립트에서 호스트 작업자의 숫자 UID·GID를 지정합니다. 일반 사용자는 `/root`를 통과할 수 없으므로 `/home/sample-4000`처럼 접근 가능한 경로를 사용합니다. 숫자 UID·GID 지정 시 계정 이름이나 홈은 자동 생성되지 않습니다. 홈이 필요한 도구는 해당 사용자가 쓸 수 있는 홈을 준비합니다. 패키지 설치가 필요하면 관리자가 `sudo docker exec -it --user root --workdir /root sample-4000 bash`로 별도 셸을 엽니다.

### 프로젝트 실행과 포트 접속

개발 앱 포트는 SSH 포트와 별개입니다. 아래 직접 SSH 설정을 마치고 컨테이너 안에서 앱이 `127.0.0.1:8080`에 수신 중이라면, 개인 PC에서 SSH 터널을 열고 `http://localhost:8080`으로 접속합니다.

```bash
ssh -N -p 4000 -L 8080:127.0.0.1:8080 dev-user@192.168.1.20
```

### 컨테이너에 직접 SSH 접속

생성 스크립트에서 직접 SSH 공개를 선택한 뒤, 서버에서 매핑을 확인하고 컨테이너에 SSH를 설정합니다. `0.0.0.0`은 서버의 모든 IPv4 인터페이스에 포트를 연결하므로 허용한 LAN 또는 VPN에서만 도달할 수 있도록 네트워크 접근을 제한합니다. 특정 LAN 인터페이스에만 묶으려면 수동 생성 시 `--publish 192.168.1.20:4000:22`처럼 서버의 실제 LAN IP를 지정합니다. [Docker 방화벽 제한](https://docs.docker.com/engine/install/ubuntu/#firewall-limitations)

```bash
# 서버 관리자
sudo docker port sample-4000 22/tcp
sudo docker exec -it --user root sample-4000 bash
```

이미 만든 컨테이너는 `docker port`로 매핑부터 확인합니다. 매핑을 바꾸려면 보존할 내부 파일과 마운트를 확인한 뒤 새 컨테이너를 생성합니다. 다음 명령은 **컨테이너 안**에서 실행합니다.

```bash
apt-get update
apt-get install openssh-server vim
adduser dev-user
```

기존 작업자 계정은 `passwd dev-user`로 비밀번호를 설정합니다. 공개키 로그인을 기본으로 두고, 비밀번호 접속이 필요한 경우 컨테이너의 `/etc/ssh/sshd_config.d/00-container-auth.conf`에 아래 설정을 둡니다. 기본 설정이 이 디렉터리를 `Include`하는지 확인합니다. 같은 설정을 여러 파일에서 지정했거나 `Match` 블록이 있으면 아래 유효 설정을 확인합니다. [Ubuntu OpenSSH 안내](https://documentation.ubuntu.com/server/how-to/security/openssh-server/)

```text
PasswordAuthentication yes
PermitRootLogin no
```

```bash
# 컨테이너 안에서 실행
mkdir -p /run/sshd
sshd -t && service ssh restart
sshd -T | grep -E '^(port|passwordauthentication|permitrootlogin|authenticationmethods) '
```

```bash
# 같은 LAN의 개인 PC에서 실행
ssh -p 4000 dev-user@192.168.1.20
```

`root@서버주소: Permission denied (publickey,password)`는 SSH 서버에 도달했지만 인증이 거부됐다는 뜻입니다. 먼저 `-p 4000`를 지정했는지 확인합니다. 생략하면 보통 호스트의 22번으로 연결됩니다. 컨테이너의 root에 비밀번호를 설정했어도 `PermitRootLogin no` 또는 `prohibit-password`이면 root 비밀번호 로그인은 거부됩니다. 위 예시에서는 `dev-user`로 접속합니다. 작업자도 거부되면 컨테이너에서 `passwd -S dev-user`, `sshd -T`의 인증 설정을 확인하고, PC에서 `ssh -v -p 4000 dev-user@192.168.1.20`으로 접속 대상과 인증 방식을 확인합니다. [OpenSSH 인증 설정](https://man.openbsd.org/sshd_config)

#### docker start와 함께 SSH 시작

컨테이너를 만들 때 `sshd`를 시작 명령에 넣으면 `docker start`가 SSH도 시작합니다. 아래의 `sample-ssh-base:1`은 `openssh-server`와 작업자 계정이 준비된 이미지의 예시입니다. 실제 이미지와 서버 LAN 주소로 바꾸고, 작업자 공개키 또는 비밀번호는 해당 컨테이너에서 설정합니다. 전달용 이미지에는 비밀번호와 SSH 호스트 개인키를 담지 않습니다.

```bash
# 서버 관리자: SSH 자동 시작용 컨테이너 생성
sudo docker run -d --name sample-ssh-auto --user root \
  --publish 192.168.1.20:2222:22 \
  --entrypoint /bin/bash sample-ssh-base:1 \
  -c 'mkdir -p /run/sshd && ssh-keygen -A && exec /usr/sbin/sshd -D -e'
```

기존 컨테이너가 호스트 포트 `2222`를 이미 사용 중이면 다른 포트를 선택합니다. 프로젝트 마운트가 필요하면 생성할 때 기존 `--mount` 옵션도 적용합니다. 작업자 인증을 설정한 후 서버에서 중지·재개하고, 개인 PC에서 다시 접속해 확인합니다.

```bash
# 서버 관리자
sudo docker stop sample-ssh-auto
sudo docker start sample-ssh-auto
sudo docker logs --tail 20 sample-ssh-auto
```

#### 기존 Bash 컨테이너에서 .bashrc 사용

`docker run -dit … bash`로 생성했고 **대화형 root Bash가 PID 1**이라면, 기존 컨테이너에서 `/root/.bashrc`를 수정할 수 있습니다. 앞 절의 OpenSSH 설치, 포트 매핑, 작업자 인증 설정을 먼저 마칩니다. 서버에서 root 셸을 엽니다.

```bash
sudo docker exec -it --user root sample-4000 bash
```

컨테이너 안에서 `/root/.bashrc`를 백업하고 파일 끝에 아래 내용을 한 번 추가합니다. PID 확인 조건은 이후 `docker exec`로 연 별도 셸에서 SSH를 다시 시작하지 않도록 합니다.

```bash
# /root/.bashrc 끝에 추가
if [ "$$" -eq 1 ]; then
    mkdir -p /run/sshd
    /usr/sbin/sshd -t && service ssh start
fi
```

호스트 SSH 세션에서 컨테이너를 중지하고 평소대로 `docker start`로 켭니다. 이 과정에서 컨테이너 SSH 접속은 끊깁니다.

```bash
sudo docker stop sample-4000
sudo docker start sample-4000
sudo docker exec --user root sample-4000 service ssh status
```

그다음 개인 PC에서 직접 SSH 접속을 확인합니다. Bash가 PID 1이 아니거나 대화형으로 시작하지 않는 구성에서는 위의 `sshd` 시작 명령 방식을 사용합니다. 수동 복구가 필요하면 서버에서 `sudo docker exec --user root sample-4000 service ssh start`를 실행합니다. [Docker exec 동작](https://docs.docker.com/reference/cli/docker/container/exec/)

## 5. 중지·재개·삭제

`docker exec`로 연 셸을 닫아도 컨테이너는 실행 중입니다. 이 안내는 `--rm`을 사용하지 않으므로 다시 시작하면 내부에 설치한 도구가 유지됩니다. VS Code의 Dev Containers 명령으로 실행 중인 컨테이너에 다시 연결하거나 `sudo docker start sample-4000`으로 시작합니다. 컨테이너를 삭제하면 내부 설치·변경은 사라지지만 bind mount한 프로젝트 파일은 서버에 남습니다.

```bash
# 서버에서 대상 컨테이너를 확인한 뒤 실행
sudo docker ps -a
sudo docker stop sample-4000
# 재개할 때
sudo docker start sample-4000
```

포트 매핑을 변경하려면 필요한 데이터와 기존 실행 옵션을 보관하고 새 컨테이너를 생성합니다. 삭제가 필요하면 데이터 보존을 확인하고 컨테이너를 중지한 뒤 `sudo docker rm sample-4000`을 실행합니다. Docker 이미지·컨테이너·볼륨을 정리하기 전에 `docker ps -a`, `docker image ls`, `docker volume ls`로 대상과 보존 데이터를 확인합니다. 전체 prune이나 볼륨 삭제를 일반 정리 절차로 사용하지 않습니다. 프로젝트 파일은 서버 백업 정책으로 별도 보관합니다.

다음 문서는 [Docker 공식 CLI](https://docs.docker.com/reference/cli/docker/)와 [원격 개발 서버 안내](./01-linux-server.md)를 참고합니다. Android 에뮬레이터·USB 장치·iOS 빌드·데스크톱 GUI는 컨테이너에 자동 전달되지 않으며 별도 지원 조건이 필요합니다.

## 6. 개발 환경 저장·다른 PC로 전달

### 환경 초기 설정을 공유

재현 가능한 초기 설정을 공유하려면 프로젝트 README에 Ubuntu 이미지 태그, `docker run` 옵션, Tools에서 선택한 런타임 버전, 설치·확인 명령, 필요한 포트, 프로젝트 의존성 복원 명령을 기록합니다. `.env.example`은 비밀값 없이 보관하고 실제 비밀값은 전달하지 않습니다. 수신 PC는 같은 CPU 아키텍처와 Docker 환경을 준비한 뒤 기록된 명령과 프로젝트 lock 파일로 다시 구성합니다.

### 특정 시점의 컨테이너 이미지 전달

**송신 서버**에서는 [export-container-image.sh](./export-container-image.sh)로 컨테이너를 선택한 뒤 새 이미지 태그와 아직 존재하지 않는 아카이브 경로를 입력합니다. 제한된 권한으로 저장된 `.tar`와 출력된 SHA-256을 수신 측에 전달합니다. 실행 중인 컨테이너는 이미지 생성 중 잠시 일시 정지될 수 있습니다.

아카이브는 SSH 계정이 쓸 수 있는 폴더에 저장하고, 전송 전에 `stat -c '%U:%G %a %n' ./dev-environment.tar`로 소유권을 확인합니다. SCP 전송 계정이 대상 위치에 쓸 수 없다면 [SCP 전송과 소유권 확인](./01-linux-server.md#scp-전송과-소유권-확인)에 따라 계정 홈에 먼저 전송합니다.

```bash
bash ./export-container-image.sh
```

**수신 서버**에서는 받은 아카이브 경로를 인자로 전달합니다. 송신 측에서 받은 SHA-256을 입력해 대조하고, 신뢰할 수 있는 이미지일 때만 불러옵니다. 로컬 이미지와 같은 태그가 있으면 그 태그가 바뀔 수 있습니다. 불러온 이미지 이름과 수신 서버에서 쓸 포트·마운트·작업 디렉터리·사용자를 선택한 뒤 컨테이너를 생성합니다.

```bash
bash ./create-dev-container.sh ./dev-environment.tar
```

예를 들어 송신 서버가 `test.tar`를 보내고 이미지 태그를 `test_2:1`로 지정했다면, 수신 서버에서 `bash ./create-dev-container.sh ./test.tar`를 실행합니다.

| 프롬프트 | 입력 예시 |
| :--- | :--- |
| 아카이브 SHA-256 | 내보내기 출력 마지막 줄에서 `test.tar` 앞에 있는 64자리 해시만 붙여 넣습니다. 앞서 출력된 `sha256:…`는 Docker 이미지 ID입니다. |
| 이미지를 불러올까요? | 해시가 일치하고 출처를 신뢰할 수 있을 때 `y`를 입력합니다. Enter 또는 `n`이면 불러오기를 취소합니다. |
| 불러온 이미지 이름:태그 | `docker image load` 출력의 `Loaded image: test_2:1`에서 `test_2:1`만 입력합니다. |

이후 위 표대로 수신 서버에서 쓸 이름과 옵션을 입력합니다. 이미지를 불러온 뒤 마지막 생성 질문에서 취소하면, 불러온 이미지는 로컬에 남습니다.

이미지에는 실행 중인 세션과 마운트 데이터가 들어가지 않습니다. 프로젝트 파일은 Git이나 별도 백업으로 전달합니다.

송신 측에 표시된 OS·CPU 아키텍처를 수신 서버가 실행할 수 있는지 확인합니다. 공유하기 전 이미지에 토큰·비밀번호·SSH 개인키가 들어 있는지 점검합니다. 수신 서버에서는 이름·포트·마운트 경로와 필요한 UID·GID를 다시 지정합니다. 수신 서버에서 실행과 데이터 복구를 확인할 때까지 원본을 보관합니다. [Docker commit](https://docs.docker.com/reference/cli/docker/container/commit/)
