# 배포와 복구 — 2026-12-14 현재

현재 운영 저장소는 `RESEARCH_STORAGE=backend`의 Oracle·OCI입니다. Oracle은 검색·작업·인계 기록을, OCI는 압축 원본·모델·체크포인트의 불변 파일을 보존합니다. 코드 저장소에는 코드, 작은 공개 보고·명세만 추가합니다. 기존 Git 상태 브랜치는 이전 이력이며 backend 장애의 대체 저장소로 사용하지 않습니다.

## 화면·보고만 바꿀 때

`Deploy dashboard to GitHub Pages`를 수동 실행하고 기본값 `ui_only=true`, `refresh=false`를 유지합니다. `estate/site/refresh_ui.py`는 기존 공개 manifest의 완전성 및 각 주요 데이터의 크기·SHA-256을 검사한 뒤, 최대 64MiB 범위에서 공개 데이터를 재사용하고 `web/` 화면만 교체합니다. 원본 DB 복원, 자료 수집, 모델 학습을 하지 않습니다.

자료의 `generated_at`, 수집일, 모델·데이터 해시는 바꾸지 않으며 `data_code_commit`에 자료를 만든 커밋을 유지합니다. `code_commit`은 새 UI 코드이고 `ui_source_release`는 직전 공개본의 manifest 해시입니다. 불완전·손상·한도 초과 데이터는 배포하지 않습니다. 실제 공개 URL의 모든 해시까지 확인한 뒤 완료로 보고합니다.

코드 push와 PR은 배포·수집·운영 데이터 복원을 유발하지 않습니다. PR에서는 작은 fixture 기반 unit/UI 검증을 실행합니다. 전체 후보/ML 검증은 `Validate complete estate dashboard`의 `full_candidate=true` 수동 실행으로 남겨두고, 먼저 저장 준비 상태 검사를 통과해야 합니다. 후보 검증은 상태를 publish하지 않습니다.

## 수동 데이터 갱신

일일 Pages 갱신과 매월 10일 잠재력 연구 예약을 해제했습니다. 잠재력 실행 완료 후에도 배포를 별도로 요청합니다. 원본 수집·잠재력·Pages·검증된 로컬 릴리스의 수동 실행은 유지합니다. 증분 수집은 저장된 원본과 체크섬을 확인하고 최근 3개월과 순환 과거 한 달을 대상으로 합니다.

수동으로 전체 릴리스를 만들려면 `ui_only=false`를 명시합니다. `refresh=true`는 거래 수집도 요청합니다. 전체 릴리스는 KB 공개 지표 조회 및 해당 월 모델 생성이 필요할 수 있으므로 단순 UI 수정에는 사용하지 않습니다.

API 키는 GitHub Actions 비공개 secret `MOLIT_API_KEY`에서만 읽습니다. 공개 소스의 이전 키 탐색은 제거했습니다. API 방식에 키가 없으면 해당 요청이 중단됩니다. 기본 공개 CSV 방식은 API 키를 쓰지 않습니다. 별도 건축물 조회 도구는 비공개 `MOLIT_APT_BASIS_KEY` 또는 실행 시 인자를 요구합니다.

## 큰 실험과 복구

1. [저장 준비 검사](docs/storage-readiness.md)로 접속, 무료 한도, 잔여 용량, 압축 예산, 실제 복원 근거를 확인합니다. 현재 API에는 필요한 운영 용량 증거가 모두 없어 대용량 실행은 차단됩니다.
2. 최초 복원 receipt와 입력 snapshot ID·해시를 고정합니다. 큰 원본은 OCI 압축 파일, 인덱스·인계·진행 상태는 DB의 작은 레코드에 저장합니다.
3. 작업은 한 시점·한 예산·짧은 기간으로 먼저 수행하고 체크포인트에서 재개합니다. 개인 주거 조건은 공개 데이터에 포함하지 않습니다.
4. 상태 publish는 최초 receipt로 compare-and-swap을 수행합니다. 충돌하면 재조회·재계산하며, 오래된 결과에 새 receipt만 붙이지 않습니다. SQL enqueue 실패도 별도로 남깁니다.
5. 손상·불완전한 스냅샷을 빈 DB·Git 재업로드·무단 전체 재수집으로 대체하지 않습니다. 기존 정상 불변 스냅샷을 검증해 복구합니다.

## 남은 관리자 조치

- 공개 이력에 있었던 이전 API 키는 소스 삭제만으로 폐기되지 않습니다. 발급처에서 폐기·재발급 후 Actions secret을 등록해야 합니다. 발급처와 GitHub secret 설정에 접근 가능한 담당자가 처리합니다. 키를 보고서·프롬프트에 붙여넣지 않습니다.
- `main`은 점검 당시 보호되지 않았습니다. 관리자 설정에서 PR 필수, 최신 검증 성공, 강제 push·삭제 제한을 적용하고 팀 규모에 맞는 리뷰 정책을 정합니다. 브랜치 설정 API 권한이 없는 세션에서는 완료로 표시하지 않습니다.
- 기존 PR #6은 충돌한 수집 작업입니다. 누락 기능을 대조하기 전 자동 병합하거나 삭제하지 않습니다. 현재 DB 경로로 필요한 변경만 옮긴 뒤 정리합니다.

## 전체 후보 근거 표시 자료

2026-10-29의 동결 표시 자료는 [별도 공개 계약](docs/candidate-evidence.md)에 따라 체크섬 고정 Release 첨부물로 공급합니다. 기존 UI 전용 배포의 예측/순위를 재사용한 뒤 `estate.site.candidate_evidence`가 57,444그룹 조회 자료를 추가합니다. 원천 거래/DB/모델 상태 저장소와 분리되며 수집이나 학습을 시작하지 않습니다.

## 2026년 12월 14일 수도권 수동 공개본

[거래·모델·추적 검증 보고서](reports/estate_capital_refresh_20261214.md)에 모집단과 고정 날짜를 기록했다. 원장과 추적 후보는 최초 고정 파일을 유지한다. 향후 모델이나 후속 관측으로 과거 파일을 덮어쓰지 않는다. 수집·후속 평가는 필요할 때만 직접 실행한다.

### 재현에 필요한 검증 자료

1. 해당 시점의 국토교통부 시도별 아파트 매매 원본과 수집 명세, 검증한 2021~2025년 이력, 직전 운영본의 공개 명세와 데이터 파일을 분리해 보관한다. 최신 조회는 당시 수집본과 다를 수 있다.
2. `estate.data.preparation.manual_snapshot`에서 월·지역·원본 해시를 대조하고, `estate.site.summary`와 `estate.site.trade_snapshot`에서 연간 통계와 최근 180일 요약을 만든다.
3. 최초 고정한 `ledger/`와 `current/selection.json`, `calibration-verified/audit.json`은 [층별 명세](metadata/forward_ledger_20261214.json)와 [후보 명세](metadata/followup_20261214.json)에 맞아야 한다. `estate.models.nowcast.valuation`을 사용한 월별 계약 재현은 별도 파일 `replay.json.gz`로 유지한다.
4. `estate.models.potential.v2.lag_audit`의 시차 비교, `estate.site.local_access`의 공공 시설 대조, `estate.research.price.cancellation_audit`의 두 수집본 해제 비교 결과를 각각 `potential-audit.json`, `access.json.gz`, `cancellations.json`에 둔다. 이들 자료에는 원천별 해시를 남긴다.
5. 후속 평가를 하려면 새 수집본의 실제 수집일과 계약일 범위가 맞아야 한다. 아래 명령은 고정 후보·원장과 관측 결과만 대조한다. 이전 수집본에서도 같은 예측 기간을 수집했다면 `--previous-source`에 경로를 주어 해제 표시를 추가 대조할 수 있다. 확인일을 앞당기거나 미관측을 0% 적중으로 바꾸지 않는다.

```powershell
python -m estate.research.price.followup --source "$source" --cohort-path "$work/current/selection.json" --ledger-folder "$work/ledger" --calibration-path "$work/calibration-verified/audit.json" --receipt-path metadata/followup_20261214.json --out "$newReport"
```

### 배포 방법

12월 14일자 입력 폴더와 승인한 커밋의 깨끗한 파일만 사용한다. 아래 변수에는 검증된 작업 폴더, 빈 출력 폴더, 새 압축 경로와 GitHub에서 병합한 커밋을 지정한다. 기존 사이트를 재배포하려면 이전에 검증한 압축 파일과 해시를 그대로 사용한다.

```powershell
python -m estate.site.manual_release --folder "$work" --site "$site" --sha "$commit"
node tests/check_bundle.cjs "$site"
python -m estate.site.local_release pack --site "$site" --output "$archive" --sha "$commit"
Get-FileHash -LiteralPath "$archive" -Algorithm SHA256
```

검증한 `site.zip` 한 개만 같은 저장소의 고유한 `estate-quantiles-...` 태그에 올린다. 기존 ‘로컬 검증 결과 배포’ 워크플로에 태그와 소문자 SHA-256을 입력한다. 별도 공개 후보 근거와 거래 요약이 연결된 뒤에는 같은 명세의 파일과 페이지별 실제 응답을 검증한다. 이번 판에는 이전 월말의 위치 기반 결과를 다시 쓰지 않는다.

### 실제 브라우저 검사

Playwright와 Chrome이 있는 검사 환경에서 공개 주소를 지정한다. 결과와 화면 캡처는 로컬에만 남긴다. 이 검사는 수동으로 실행한다.

```powershell
$base = "https://jaesung0804.github.io/turbo-potato/"
foreach ($mode in "desktop", "mobile") {
    python tests/browser_navigation.py --base $base --output "$qa" --mode $mode
    python tests/browser_interactions.py --base $base --output "$qa" --mode $mode
}
python tests/browser_breakpoints.py --base $base --output "$qa"
```
