# PATCHES.md — hookify-global 변경 고지

본 문서는 Apache License 2.0 §4(b)의 변경 고지(Notice of Modification) 역할을 한다.
hookify-global 은 Anthropic 의 hookify 플러그인을 fork 하여 결정적 패치로 개선한 배포본이며,
**Anthropic 의 공식 플러그인이 아니다.**

## upstream 출처
- 레포: https://github.com/anthropics/claude-plugins-official
- 경로: `plugins/hookify`
- 추적 방식: git submodule + sparse-checkout(cone, `plugins/hookify` 만 실체화), `branch = main`
- 고정 SHA(pinned): `578b490d4bba80630e65880fc938fe6a78894244`
  - 현재 SHA 는 레포 루트 `UPSTREAM_SHA` 및 submodule gitlink 에 기록된다.

## fork 목적
원본 hookify 는 (1) 전역 규칙 미지원, (2) Windows/한글 UTF-8 인코딩 문제, (3) 읽기 도구 오발동,
(4) 차단 사유 미전달, (5) 훅 커맨드 공백 경로 문제가 있다. hookify-global 은 원본을 훼손하지 않고
`patches/` 의 결정적 diff 로만 이를 개선해, upstream 변경 후에도 재적용·충돌 해소가 쉽도록 한다.

## 변환 원칙
- 변환의 진실 원천은 `patches/` 의 `.patch` 파일이다. `dist/` 를 손으로 고치지 않는다.
- `dist/` 는 `build.py` 가 staging 에 패치를 적용해 결정적으로 생성한 배포 본체다.
- 패치 경로는 hookify 루트 상대(`a/core/...`, `b/hooks/...`)이며 개행은 LF 로 고정한다.

## 전역 vs 프로젝트 규칙 — override 가 아니라 합산(additive)
전역 규칙(`~/.claude/hookify.*.global.md`)과 프로젝트 규칙(`.claude/hookify.*.local.md`)은
**같은 이름이라도 서로 override 하지 않고 둘 다 발동한다(additive).** 단, `os.path.realpath` 가
동일한 실제 경로는 한 번만 로드해 이중 로드를 방지한다(예: 심볼릭 링크).

## 패치 목록

### 01-utf8-encoding.patch (P0)
- **변경 파일**: `core/config_loader.py`, `core/rule_engine.py`
- **의도**: 규칙 파일·트랜스크립트를 `encoding='utf-8'` 로 연다.
- **근거**: Windows 기본 인코딩(cp949 등)에서 이모지(⚠️)·한글이 깨지거나 `UnicodeDecodeError` 로 로드 실패한다.
- **수용 기준**: 이모지+한글 규칙 파일이 정상 로드되고 메시지가 보존된다.

### 02-py38-annotations.patch (P0)
- **변경 파일**: `core/config_loader.py`
- **의도**: docstring 직후, 다른 import 보다 앞에 `from __future__ import annotations` 를 추가한다.
- **근거**: `extract_frontmatter` 의 `tuple[Dict[str, Any], str]` 반환 애너테이션이 Python 3.8 런타임에서 평가 실패한다. 애너테이션을 문자열로 지연 평가해 import 를 성공시킨다.
- **수용 기준**: Python 3.8 에서 `import core.config_loader` 가 성공한다.

### 03-hook-execform.patch (P0, Windows 런처 치환)
- **변경 파일**: `hooks/hooks.json`
- **의도**: 4개 이벤트(PreToolUse·PostToolUse·Stop·UserPromptSubmit) 훅 command 의 `python3` 를 `py -3` (Windows Python 런처)으로 치환한다. shell-form(`command` 문자열, `args` 없음)과 `"${CLAUDE_PLUGIN_ROOT}/hooks/X.py"` 의 따옴표 처리는 upstream 그대로 유지한다.
- **근거**: Windows 에서 `python3` 는 `.cmd` shim 또는 Microsoft Store 별칭이라 환경에 따라 실패(exit 9009 / "Python")한다. `py -3` 는 런처가 설치된 Windows 에서 안정적으로 Python 3 을 찾는다.
- **금지 사항(과거 회귀)**: exec form(`command`+`args`)으로 전환하지 말 것. 셸 없이 spawn 하면 `.cmd` shim 이 실행되지 못해 모든 훅이 exit 9009 로 실패한다(`spawnSync('python3', [...], {shell:false})` → 9009, `{shell:true}` → 0).
- **제약**: `py` 런처가 없는 환경(Linux·macOS 등)에서는 훅이 실행되지 않는다. 비-Windows 에서 쓰려면 이 패치를 비워 upstream 의 `python3` 를 유지하라.
- **수용 기준**: dist 의 hooks.json 4개 훅이 모두 `py -3 "..."` shell-form 이고 `args` 가 없다.

### 04-global-rules-dedup.patch (P1, 본래 목표)
- **변경 파일**: `core/config_loader.py`
- **의도**: `load_rules()` 가 프로젝트 글롭(`.claude/hookify.*.local.md`)과 전역 글롭(`~/.claude/hookify.*.global.md`)을 모두 수집한다. 프로젝트 먼저·전역 나중, 각 글롭은 정렬, `os.path.realpath` 기준 중복 제거.
- **근거**: 전역 규칙을 임의 프로젝트에 적용하기 위함.
- **수용 기준**: 전역 규칙이 임의 프로젝트에 적용되고, 같은 파일이 두 번 로드되지 않는다(합산 의미는 위 참조).

### 05-read-event.patch (P1)
- **변경 파일**: `hooks/pretooluse.py`, `hooks/posttooluse.py`, `core/rule_engine.py`
- **의도**: `Read`·`Glob`·`Grep`·`LS` 를 `read` 이벤트로 매핑하고, `_extract_field` 가 읽기 전용 경로를 추출한다(`Read`=`file_path`, `LS`=`path`, `Glob`/`Grep`=`path` 가 있을 때만, `pattern` 은 경로로 보지 않음).
- **근거**: `event: file` 규칙이 Read/Glob/Grep/LS 에서 오발동하던 문제 차단. 공식 PreToolUse 입력 스키마(Read=file_path, Glob/Grep=pattern+path 선택)와 일치.
- **수용 기준**: `event: file` 규칙이 Read/Glob/Grep/LS 에서 미발동, Edit/Write 에서는 발동. Glob 에 `path` 가 없으면 무크래시.

### 06-block-reason.patch (P1)
- **변경 파일**: `core/rule_engine.py`
- **의도**: 차단 응답을 이벤트별로 분기한다. PreToolUse 는 `hookSpecificOutput.permissionDecision="deny"` + `permissionDecisionReason`, PostToolUse·Stop·UserPromptSubmit 는 top-level `decision: "block"` + `reason`.
- **근거**: 공식 문서상 PreToolUse 만 `hookSpecificOutput` 차단 경로를 쓰고, 나머지 차단 이벤트는 top-level `decision`/`reason` 을 쓴다. 모델에 차단 사유를 정확히 전달한다.
- **수용 기준**: PreToolUse 차단엔 `permissionDecisionReason` (중복 콘솔 출력 방지를 위해 `systemMessage` 미포함), Post·Stop·UserPromptSubmit 차단엔 top-level `reason`.

### 07-commands-global-rules.patch (P1)
- **변경 파일**: `commands/list.md`, `commands/configure.md`
- **의도**: 두 슬래시 명령(`/hookify:list`·`/hookify:configure`)이 프로젝트 규칙(`.claude/hookify.*.local.md`)뿐 아니라 전역 규칙(`~/.claude/hookify.*.global.md`)도 Glob 으로 수집하도록 한다. 두 명령의 `allowed-tools` 에 Bash 가 없어 `~` 셸 확장이 불가하므로, 해소된 절대 홈 `.claude` 경로를 Glob 의 `path` 인자로 넘긴다.
- **근거**: 런타임 로더(`load_rules`, patch 04)는 이미 전역 규칙을 로드하지만, list·configure 명령은 로컬만 글롭해 전역 규칙이 목록·토글에서 누락됐다.
- **수용 기준**: dist `commands/list.md`·`commands/configure.md` 가 전역 글롭(`hookify.*.global.md` + 홈 `.claude` 의 `path`)을 지시한다.

### 08-cwd-scope.patch (P1)
- **변경 파일**: `core/config_loader.py`, `core/rule_engine.py`
- **의도**: 룰 frontmatter 에 `cwd_scope`(bool)·`cwd_pattern`(정규식) 플래그를 추가한다. `cwd_scope: true` 이고 `cwd_pattern` 이 PreToolUse 훅 입력의 `cwd`(세션 작업 디렉터리)와 매칭될 때만 룰이 발동하고, 불일치 워크스페이스에서는 skip 한다. `cwd_scope` 미설정(기본 false) 시 기존처럼 전역 발동한다.
- **근거**: 전역 룰(`*.global.md`)을 특정 워크스페이스에서만 적용하기 위함. 기존에는 command 문자열의 경로를 negative lookahead 로 제외해야 해 대상 폴더가 늘면 관리가 불가능했다. 플래그 1개(`cwd_scope`)로 전역/워크스페이스 스코프를 전환한다.
- **수용 기준**: `cwd_scope: true` + `cwd_pattern` 일치 워크스페이스에서 룰 발동, cwd 불일치 워크스페이스에서 미발동. `cwd_scope` 부재 룰은 기존과 동일하게 전역 동작(하위호환). `cwd_pattern` 의 경로 구분자는 `[\\/]` 로 Windows(`\`)·POSIX(`/`) 모두 매칭한다.
- **fail-safe**: `cwd_scope: true` 인데 `cwd_pattern` 이 비면(오타·누락) 전역 차단으로 새지 않도록 어디서도 발동하지 않는다. cwd 가 부재·`null` 이면 빈 문자열로 수렴해 미발동한다(`TypeError` 없음).

### 09-cwd-path-scope.patch (P1)
- **변경 파일**: `core/config_loader.py`, `core/rule_engine.py`
- **의도**: 룰 frontmatter 에 `cwd_path_scope`(bool) 플래그를 추가한다. `cwd_path_scope: true` 면 bash·powershell 명령 인자 또는 편집 도구(Edit·MultiEdit·Write)의 `file_path` 에서 파일 경로를 추출해, 그 경로가 세션 cwd 안을 가리킬 때만 룰이 발동한다. cwd 밖만 가리키거나(예: `~/.claude/x`) 경로를 특정할 수 없으면(경로 토큰 없음, 예: `ls`·`python build.py`) skip 한다.
- **근거**: 프로젝트 안 파일을 건드리는 shell 은 통제(ctx 유도)하되, 프로젝트 밖(`~/.claude` 등) 작업과 경로 없는 명령은 허용하기 위함. 기존 command 문자열 negative-lookahead 경로 제외 방식을 일반화한다. 임의 shell 문자열 파싱은 휴리스틱(구분자 `/`·`\`·`~` 토큰만 경로로 인식)이라 best-effort 이며, 오판 시 over/under-block 은 ctx 유도 목적상 치명적이지 않다.
- **수용 기준**: 명령이 cwd 안 경로(`./src/x`·절대 in-cwd) 포함 → 발동. cwd 밖 절대경로만(`~/.claude/x`) → skip. 경로 토큰 없음(`ls`·`build.py`) → skip. 안+밖 혼합 → 발동(안 경로 존재). 편집 도구는 `file_path` 가 cwd 안 → 발동, 밖 → skip(`command` 키 없어도 동작). `cwd_path_scope` 부재 룰은 영향 없음(하위호환). `cwd_scope`(patch 08)와 독립이며 병용 가능(둘 다 AND).
- **한계(휴리스틱)**: 구분자(`/`·`\`·`~`) 있는 토큰만 경로로 본다. 따라서 cwd 루트의 구분자 없는 파일명(`rm config.json`)·`$VAR` 로 조립된 경로는 미감지(skip), `sed s/a/b/`·`echo a/b` 등 슬래시 포함 비경로 토큰은 과차단될 수 있다(URL `scheme://…` 은 예외 처리). 공백 포함 경로는 `split()` 로 분절될 수 있다. `command` 와 `file_path` 둘 다 없는 도구(예: WebFetch)에는 발동하지 않는다. ctx 유도 목적상 오판은 비치명적이며 정밀 분석엔 셸 토크나이저가 필요하다(범위 외).

### 10-cwd-path-scope-bare-msys.patch (P1)
- **변경 파일**: `core/rule_engine.py`
- **의도**: patch 09 의 경로 판정에서 두 가지 미감지를 닫는다. (1) 구분자 없는 토큰도 cwd 아래에 실제로 있으면(`os.path.lexists(cwd/tok)`) 경로로 본다. (2) Windows 에서 MSYS 경로(`/c/...`)를 `C:/...` 로 바꾼 뒤 판정한다.
- **근거**: `grep -rn X src` 와 `cd /c/proj && grep ...` 가 cwd 안을 건드리는데도 `block-shell` 을 우회했다. Python 3.14 의 `os.path.isabs('/z/...')` 가 `False` 라서 MSYS 경로가 `Z:\z\...` 로 풀렸다.
- **수용 기준**: cwd 에 `src/` 가 있으면 `grep X src` → 발동. cwd 에 `build.py` 가 있으면 `python build.py` → 발동. Windows 에서 `/c/<cwd>` 를 가리키는 토큰 → 발동. 없는 이름(`grep X nosuchdir`)·`ls`·`cmd /c dir`·URL·cwd 밖 경로 → skip(patch 09 와 동일). 빈 토큰(`""`)은 무시한다.
- **동작 변경**: patch 09 의 "`python build.py` → skip" 은 cwd 에 `build.py` 가 실제로 있으면 더 이상 성립하지 않는다. `dotnet build X.sln`·`graphify update .` 처럼 cwd 항목을 인자로 받는 비변경 명령도 발동한다.
- **한계**: 인자 이름이 cwd 항목 이름과 우연히 같으면 경로로 오인한다(예: `build/` 폴더가 있을 때 `git checkout build`). MSYS 변환은 `/<한 글자>/` 로 시작할 때만 하므로 `/c` 단독 토큰은 바꾸지 않는다. `--opt=src/x` 값 분리·리다이렉션 접두 제거·`shlex` 분리는 범위 외다.

### 11-hook-event-filter.patch (P1)
- 변경 파일: `core/config_loader.py`, `core/rule_engine.py`, `skills/writing-rules/SKILL.md`
- 의도: 룰 frontmatter 에 `hook_event` 를 추가한다.
  값에 적은 Claude Code hook event(`PreToolUse`·`PostToolUse`·`Stop`·`UserPromptSubmit`)에서만 룰이 발동한다.
  값은 문자열 하나, 쉼표 목록(`PreToolUse, Stop`), YAML 목록을 받고 대소문자를 무시한다.
- 근거: 룰 조건은 `tool_input` 만 비교하므로 같은 룰이 PreToolUse 와 PostToolUse 에서 똑같이 맞는다.
  그래서 `warn` 룰은 도구 한 번에 경고를 두 번 냈고, 한 시점만 고를 방법이 없었다.
- 수용 기준: `hook_event: PreToolUse` 룰은 PreToolUse 입력에서 발동하고 PostToolUse·Stop 입력에서 발동하지 않는다.
  `hook_event` 가 없거나 빈 값인 룰은 기존처럼 모든 hook event 에서 발동한다(하위호환).
  hook 입력에 `hook_event_name` 이 없으면 `hook_event` 가 있는 룰은 발동하지 않는다.
- 알 수 없는 값: 오타(`PreTool`)나 `true`·`false` 처럼 hook event 이름이 아닌 값이면 그 룰은 어디서도 발동하지 않는다.
  `block` 룰이면 차단이 조용히 사라지므로 값을 정확히 적어야 한다.

## 라이선스
- 원본·본 fork 모두 Apache License 2.0. 레포 루트와 `dist/` 양쪽에 `LICENSE` 를 포함한다.
- Anthropic 상표나 "official" 표기를 사칭하지 않는다.
