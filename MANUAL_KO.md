# PGS 사용 설명서 — 3K Wolfrom Gearbox 구성 및 설계

_PGS (Planetary Gear Set Sizing Tool) — Simple & Wolfrom 유성기어장치 치수 결정 도구_

* [English Manual (MANUAL.md)](MANUAL.md) | [README_KO.md](README_KO.md)

이 문서는 `PGS.py`, `GPG.py`, `CPG.py`, `interference.py`, `design.py` 소스 코드에 기반하여,
본 프로그램으로 **3K형 Wolfrom 유성기어장치(Wolfrom Gearbox)** 를 구성하고 설계하는 절차,
핵심 알고리즘과 이론, 그리고 프로그램의 플로우차트를 설명한다.

---

## 목차

1. [프로그램 개요와 기어 계통 구조](#1-프로그램-개요와-기어-계통-구조)
2. [3K Wolfrom Gearbox 구성 및 설계 순서](#2-3k-wolfrom-gearbox-구성-및-설계-순서)
3. [핵심 알고리즘과 이론](#3-핵심-알고리즘과-이론)
4. [플로우차트](#4-플로우차트)
5. [조합 사전 탐색 도구 (PRE-OPT_3K-WOLFROM)](#5-조합-사전-탐색-도구-pre-opt_3k-wolfrom)

---

## 1. 프로그램 개요와 기어 계통 구조

### 1.1 파일 구성

| 파일 | 역할 |
|------|------|
| `design.py` | GUI 진입점 (Tkinter/ttk 입력 화면, 진행률·소요시간 바, Run·Animation·Tip Check·Load·Save 이벤트 처리, 비차단 matplotlib 도면·프리뷰 출력, Markdown 렌더링, 보고서·PNG·기어별 CSV 및 FGPG2 결과 저장) |
| `animation.py` | 인터랙티브 2D 유성기어박스 애니메이션 팝업 — 계산된 정확한 속도비로 모든 기어 요소를 애니메이션하며 구속 모드·스테이지 전환, 재생 제어, 실시간 기구학 테이블 제공 |
| `PGS.py` | 유성기어장치 치수 계산기 (치수 배치 해, 기어비, 기하학적 제약 검사) |
| `GPG.py` | 인볼루트 치형 프로파일 생성기 (외/내접 기어 공용) |
| `CPG.py` | 사이클로이드 치형 프로파일 생성기 (`GPG`와 동일 인터페이스의 교체용 모듈) |
| `interference.py` | 1피치 운동학적 회전 스윕 이끝 간섭 검증기 및 최악 위상 확대 도면기 (Involute·Cycloid 공용) |
| `FGPG2_CLI.py` | 이식된 FGPG2 CLI 진입점 (`FGPG2_CLI.py <Inputs.csv> [involute\|cycloid]`) — 기어별 Result 파일을 재생성 |
| `PGS_CLI.py` | 명령줄(헤드리스) 실행기 — `.md` 리포트의 `## Input Parameters`를 읽어 GUI와 동일한 계산을 수행하고, SaveAll/SaveOK/SaveMD 옵션에 따라 결과 파일을 저장 (§2.9) |
| `fgpg2/` | 프로젝트에 이식된 FGPG2 치형 생성 패키지 (`gear.py`, `cycloid.py`, `exporters.py`, `plotter.py`) — Save 시 `Result.csv`/`Result.dxf`/`Result1.png`/`Result2.png`를 인프로세스로 생성 |
| `PGS.bat` / `PGS.sh` | OS별 실행 스크립트 |
| `PRE-OPT_3K-WOLFROM.py` | 조합 사전 탐색 GUI — 3K-Wolfrom 파라미터 공간을 스캔하여 기하적으로 성립 가능한 조합을 표로 나열, `Result.xlsx` 저장 및 선택 조합을 `design.py`로 연동 (§5) |
| `PRE-OPT_3K-WOLFROM.bat` / `PRE-OPT_3K-WOLFROM.sh` | PRE-OPT 전용 실행 스크립트 |

### 1.2 Wolfrom(3K) 유성기어장치의 구조

프로그램이 다루는 3K형 Wolfrom 기어장치는 **캐리어(Carrier) 하나를 공유하는 2단 유성기어 세트**이다. 총 6개의 기어로 구성된다.

```
             ┌─────────────── 1단 (Module m1) ───────────────┐
   입력 ⊙── Gs1 (태양기어, Zs1) ── Gp1 (유성기어, Zp1) ── Gr1 (링기어, Zr1, 고정)
                         │
                    캐리어 (반경 dc/2 위에 Gp1과 Gp2가 강체 결합)
                         │
             ┌─────────────── 2단 (Module m2) ───────────────┐
              Gs2 (태양기어, Zs2) ── Gp2 (유성기어, Zp2) ── Gr2 (링기어, Zr2, 출력)
```

- **1단**: 태양기어 `Gs1` ↔ 유성기어 `Gp1` (외접), `Gp1` ↔ 링기어 `Gr1` (내접), 모듈 `m1`
- **2단**: 태양기어 `Gs2` ↔ 유성기어 `Gp2` (외접), `Gp2` ↔ 링기어 `Gr2` (내접), 모듈 `m2`
- **유성기어 결합**: `Gp1`과 `Gp2`는 서로 다른 직경을 가지면서 같은 축 위에서 일체화되어 캐리어 반경 `dc/2`에 놓인다.
- **3K 동작**: 태양기어 `Gs1`(입력) — 링기어 `Gr1`(고정) — 링기어 `Gr2`(출력). 캐리어는 토크를 전달하지 않고 유성기어의 자리만 지지한다("Type-3K : Carrier Free").

### 1.3 기어 종류(Type 코드)

| Type 코드 | 의미 |
|-----------|------|
| 0 | Simple (단순 단단) |
| 1 | 3K-Wolfrom (두 링기어의 치수 차로 감속비를 조절) |

두 링기어의 치수 차 $|\,|Z_{r1}| - |Z_{r2}|\,|$ 는 두 독립 입력($Z_{r1}$, $Z_{r2}$)으로 정해지는 값이며, 감속비의 크기를 좌우한다 (§3.2, §3.4-c 참조).

---

## 2. 3K Wolfrom Gearbox 구성 및 설계 순서

### 2.1 Step 0 — 실행

```bash
uv sync            # 최초 1회: 의존성 설치
uv run design.py   # GUI 실행 (또는 Windows: PGS.bat / Linux: ./PGS.sh)
uv run design.py Result/README.md   # 보고서 경로 인자 → 시작 시 파라미터 자동 입력 후 바로 계산
uv run PRE-OPT_3K-WOLFROM.py  # 조합 사전 탐색 (§5; Windows: PRE-OPT_3K-WOLFROM.bat / Linux: ./PRE-OPT_3K-WOLFROM.sh)
```

### 2.2 Step 1 — 감속비 요구치를 Type 및 링 치수(Zr1·Zr2) 선택으로 변환

3K 감속비는 근사적으로 $i_{3K} \approx \dfrac{Z_{r1}/Z_{s1}}{1 - \dfrac{Z_{r1} Z_{p2}}{Z_{r2} Z_{p1}}}$ 형태이며, 두 링기어의 치수 차 $|\,|Z_{r1}| - |Z_{r2}|\,|$ 가 작을수록 감속비가 커진다.

- **Type 콤보박스**에서 `Simple` 또는 `3K-Wolfrom` 중 선택한다.
- 두 링기어 치수 `Ring1 Teeth, Zr1` 와 `Ring2 Teeth, Zr2` 는 **독립 입력 변수**로, 각각 1단·2단 링기어 치수를 직접 기입한다 (§3.2 참조).
- `3K-Wolfrom`을 선택하면 `Planet2 Teeth, Zp2` 바로 아래에 `Ring2 Teeth, Zr2` 입력란이 표시된다.
- `Simple`을 선택하면 2단 관련 입력(`Module2, m2` · `Shift factor, Gp2.X` · `Ring2 Teeth, Zr2` · `Planet2 Teeth, Zp2`)이 숨겨진다. Plot 옵션도 1단 전용(`Stage1`/`Gs1`/`Gp1`/`Gr1`)만 제공한다.
- 감속비를 높이려면 두 링기어의 치수 차가 작아지도록, 감속비를 낮추려면 치수 차가 커지도록 $Z_{r2}$ 를 조정한다 ($Z_{r1}$ 와 조합).
- GUI 기본값은 `3K-Wolfrom` / `Zr1 = 90.0` · `Zr2 = 54.0` 이다 (이때 $m_1=0.8$, $m_2=1.2$, $N_p=3$, $Z_{p2}=20$, $Z_{s1}=12$ 이면 감속비 58.5).

### 2.3 Step 2 — 독립 설계 변수 입력 ("Planetary System" 카드)

3K Wolfrom 시스템의 독립 설계 변수는 정확히 7개($m_1$, $m_2$, $N_p$, $Z_{r1}$, $Z_{r2}$, $Z_{p2}$, $Z_{s1}$)이다. 나머지 치수(`Zp1`, `Zs2`)와 직경들은 자동으로 결정된다. **Simple**은 1단만 존재하므로 `Zr2`·`Zp2`를 입력하지 않고, `m2`·`Gp2.X`는 비활성화된다.

| 입력 항목 | 기호 | 의미 / 선정 지침 |
|-----------|------|------------------|
| Planet number, Np | $N_p$ | 유성기어 개수 [ea], > 2 (등간 배치·조립 조건을 만족해야 함) |
| Module1, m1 | $m_1$ | 1단 모듈 [mm], > 0 |
| Module2, m2 | $m_2$ | 2단 모듈 [mm]. 통상 $m_2 > m_1$ |
| Sun1 Teeth, Zs1 | $Z_{s1}$ | 1단 태양기어 치수 [ea] — **기어비를 직접 좌우하는 값** |
| Ring1 Teeth, Zr1 | $Z_{r1}$ | 1단 링기어 치수 [ea] — **직접 입력** (Simple·Wolfrom 공통) |
| Planet2 Teeth, Zp2 | $Z_{p2}$ | 2단 유성기어 치수 [ea] — **3K-Wolfrom만 직접 입력** |
| Ring2 Teeth, Zr2 | $Z_{r2}$ | 2단 링기어 치수 [ea] — **3K-Wolfrom만 직접 입력** |
| Input rated speed, ns1 | $n_{s1}$ | 태양기어 `Gs1`의 정격 입력 회전수 [rpm] — **Speed 블록(§3.4-e·f) 및 속도 연동 교반 손실(§3.8) 계산에 사용** |

> UI 배치 순서는 **Type → Planet number Np → Module1 m1 → Module2 m2 → Sun1 Zs1 → Ring1 Zr1 → Planet2 Zp2 → Ring2 Zr2 → Input rated speed ns1** 이다.

### 2.4 Step 3 — 치형 상세 파라미터 입력 ("Involute Gear Spec" 카드)

| 입력 항목 | 기호 | 의미 |
|-----------|------|------|
| Shift factor, Gs1.X | $x_{s1}$ | 1단 태양기어 전위계수. `Gp1.X`와 함께 캐리어 반경을 결정 |
| Shift factor, Gp1.X | $x_{p1}$ | 1단 유성기어 전위계수 |
| Shift factor, Gp2.X | $x_{p2}$ | 2단 유성기어 전위계수 (자동으로 $x_{s2}=-x_{p2}$ 가 되어 2단 외접 물림이 성립) |
| Tolerance, e1 | $e_1$ | **DIN 3967 공차 등급, 1단** — `g21`~`g28` 읽기 전용 셀렉트박스(기본 `g26`). 이 등급의 치두께 공차 밴드 **중간값**에서 1단 백래시 계수 $B$ 를 자동 산출한다(§3.10). 사용자가 B 를 직접 입력하지 않는다 |
| Tolerance, e2 | $e_2$ | **DIN 3967 공차 등급, 2단** — `g21`~`g28` 읽기 전용 셀렉트박스(기본 `g26`). 2단 백래시 계수 산출에 사용하며 Simple 타입에서는 비활성(2단 없음) |
| Addendum factor, A | $A$ | 임의 높이 계수 |
| Dedendum factor, D | $D$ | 임의 깊이 계수 |
| Pressure angle, α | $\alpha_0$ | 압력각 [deg] (표준값 20°일 때만 간섭 검사가 유효) |
| Hob end radius, C | $C$ | 호브 선단 코너 반경 [mm] (루트 필렛 형상) |
| Tooth end radius, E | $E$ | 치 끝단 라운딩 반경 [mm] |

**손실 파라미터 ("Loss Parameters" 카드)** — 총 10개 항목이 편집 가능하다(마찰·손실 계수 7종은 콤보박스로 프리셋 선택 또는 0 이상 임의 수치 직접 입력 가능, `0` 입력 시 해당 손실 제외; 베어링은 4개 위치별로 분리되며 기하 기반 계수 $k$ 가 자동 적용된다). 치면은 **동적 미끄럼(μd) · 정지 미끄럼(μs) · 구름(μr)** 3종 마찰계수로 모델링되어, 정상 운전(동적)과 정지 이탈(정적) 두 영역을 분리 평가한다:

| 입력 항목 | 기호 | 프리셋 (기본값) | 의미 |
|-----------|------|-----------------|------|
| Tooth dyn. friction, μd | $\mu_d$ | `0.08 (Grease)` (기본), `0.05 (Oil)`, `0.03 (Synthetic Oil / EP)`, `0.10 (Low-speed Grease)`, `0.15 (Dry / Unlubricated)` | 치면 **동적(운전 중)** 미끄럼 마찰계수 (기존 PGS의 $\mu$) |
| Tooth static friction, μs | $\mu_s$ | `0.12 (Grease std, 1.5×μd)` (기본), `0.08 (Synthetic Oil / EP)`, `0.10 (Oil)`, `0.15 (Grease low-temp / conservative)`, `0.20 (Boundary / unlubricated)`, `0.25 (Dry, high friction)` | 치면 **정지 이탈(Breakaway)** 미끄럼 마찰계수 — $n_{s1}=0$ 기준. 정지 상태의 경계윤활은 통상 동적 값의 1.35~2.2배이므로 $\mu_s \ge \mu_d$ 가 일반적이다 |
| Tooth rolling friction, μr | $\mu_r$ | `0.0015 (Ground, Ra≈0.4 μm)` (기본), `0.0008 (Honed, Ra≤0.2 μm)`, `0.003 (Skived / Shaved, Ra≈0.8 μm)`, `0.005 (Hobbed / Shaped, Ra≈1.6 μm)`, `0.01 (Rough / sintered, Ra≥3.2 μm)`, `0.0 (Not considered / legacy)` | 치면 **구름** 마찰계수 (동적·정지 두 영역에 모두 적용). `0.0` 입력 시 기존 순수 미끄럼 모델과 완전히 동일 |
| Input bearing, μb_in | $\mu_{b,\text{in}}$ | `0.002 (Ball)` (기본), `0.005 (Roller)`, `0.05 (Bushing)`, `0.0 (Floating/None)` | 입력축(Gs1) 지지 베어링 마찰계수 ($k_{\text{in}} = d_{b,\text{in}}/d_{s1}$) |
| Planet bearing, μb_p | $\mu_{b,p}$ | `0.002 (Ball/Needle)` (기본), `0.005 (Roller)`, `0.05 (Bushing)`, `0.0 (None)` | 유성 핀 베어링 마찰계수 (캐리어 동력 순환 루프 내부, $d_{\text{pin}}/d_p$) |
| Carrier bearing, μb_c | $\mu_{b,c}$ | `0.002 (Ball)` (기본), `0.005 (Roller)`, `0.05 (Bushing)`, `0.0 (Floating/None)` | Wolfrom Type-3K 자유 회전 캐리어 지지 베어링 마찰계수 ($k_c = d_c/(d_{s1}+d_{r1})$; Simple 모드에서는 비활성, Carrier Fixed 시 0, Carrier Output 시 Output 베어링과 통합하여 이중 계상 방지) |
| Output bearing, μb_out | $\mu_{b,\text{out}}$ | `0.005 (Crossed Roller)` (기본), `0.002 (Ball)`, `0.01 (Preloaded CRB)`, `0.05 (Bushing)`, `0.0 (None)` | 출력축/하우징 베어링 마찰계수 (Ring 출력 시 $k_{\text{out}} = (d_{r,\text{out}}+4m_{\text{out}})/d_{r,\text{out}}$, Carrier 출력 시 $k_{\text{out}} = 0.5(d_{s1}+d_c)/d_c$ 로 1회 적용) |
| Seal loss, ζs | $\zeta_s$ | `0.0 (None)` (기본), `0.005 (Low-fric)`, `0.01 (Lip seal)`, `0.02 (Double-lip)` | 입·출력 축 실(Seal) 무부하 손실 비율 |
| Churning coeff, kc | $k_c$ | `0.005 (Grease)` (기본), `0.015 (Oil splash)`, `0.002 (Oil mist)`, `0.0 (None)` | 기준 속도 `1000 rpm`에서의 윤활 교반(Churning) 손실 계수 — 입력 속도 $n_{s1}$ 과 연동 ($\propto (|n_{s1}|/1000)^2$). 정지 이탈 영역에서는 `0` 으로 처리 |
| Rated input torque, T_in | $T_{\text{in,rated}}$ | `5.0` (기본), `0` 초과 임의 값 [Nm] | 입력축 **정격 토크** — 민감도 차트의 부하 기준 $T_{\text{out,ref}} = T_{\text{in,rated}}\,|i|$ 를 결정 |

> **GUI 스크롤바 및 Result 검색 안내**: 좌측 입력 패널(`Planetary System` · `Involute Gear Spec` · `Loss Parameters` · `Plot`)은 세로 스크롤바와 마우스 휠 스크롤을 지원하며, 기본 창 높이는 전체 스택 높이의 약 70% 수준으로 컴팩트하게 열립니다. 우측 `Result` 헤더 맨 우측의 **Search 입력창**(`Ctrl+F` 단축키, `Enter`/`Shift+Enter` 또는 `▲`/`▼` 이동, `Esc`/`×` 초기화)으로 출력 리포트 내 키워드를 즉시 검색·하이라이트할 수 있습니다.

**참고 — 링기어 전위계수($x_{r1}, x_{r2}$)는 입력하지 않는다.**
두 링기어의 전위계수는 프로그램이 캐리어 반경에서 "플랭크 여유 없는 무백래시 내접 물림"이 되도록 자동 산출한다(§3.5 참조). 선택한 DIN 3967 공차 등급(`e1`/`e2`)에서 산출된 백래시 계수 $B$ 가 그 위에 덧붙는 플랭크 여유로 작동한다(§3.10).

### 2.5 Step 4 — Plot 옵션과 치형 종류 선택

**Plot option** — 프리뷰 인터랙티브 창과 **저장 시 도면 범위**를 결정한다:

- 개별 기어: `Gs1` / `Gp1` / `Gr1` (1단), `Gp2` / `Gr2` (2단, Wolfrom 한정) — 선택한 기어 하나만 도면
- 구성 단위: `Stage1`(1단만) / `Stage2`(2단만, **Wolfrom 한정**) / `Total`(1·2단 전체 겹침 도면)
- Simple에서는 1단 전용 옵션(`Stage1` / `Gs1` / `Gp1` / `Gr1`)만 제공된다.
- 유성기어(`Gp1`, `Gp2`) 선택 시 `Np`개의 유성기어 배열이 그려진다. 이때 $i$번째 유성기어($\phi_i = 2\pi i / N_p$)는 공전 배치 전 자체 중심 기준 자전 위상($\beta_{p1,i} = +(Z_{s1}/Z_{p1})\phi_i$, $\beta_{p2,i} = -(|Z_{r2}|/Z_{p2})\phi_i$)으로 자동 정렬되므로, 연속 물림(비인수분해) 조합에서도 모든 유성기어가 태양·링기어와 정확히 맞물려 표시된다(§3.9 참조).

색상 규칙: 1단 기어는 **회색 계열**(인볼루트 = `dimgray`, 사이클로이드 = `#95c4ed`), 2단 기어는 **검정/남색 계열**(인볼루트 = `black`, 사이클로이드 = `#19609d`)로 구분된다.

**Teeth profile** — 치형 프로파일 종류를 선택한다:

- `Involute Teeth`(GPG) 또는 `Cycloid Teeth`(CPG) 중 하나만 선택
- **`All`** — **인볼루트와 사이클로이드 두 프로파일을 동시에 겹쳐서** 도면. 각 프로파일은 고유 색상으로 구분되어 어느 Plot 선택 옵션에서도 함께 표시된다.

> **참고 — 저장 시 산출 파일명**: `Plot option`과 무관하게 **전체 대상에 대해 도면을 모두 저장**한다. 파일명 규칙은 §2.6 Save 단계의 [결과 파일] 목록 참조.

### 2.6 Step 5 — Run · Animation · Tip Check · Load · Save 버튼 (계산 · 애니메이션 · 간섭 확인 · 재사용 · 파일 저장)

**Run**을 누르면 빠른 실행을 위해 `result/` 디렉토리에 `README.md`, 링크된 요약 도면 2종(`Involute_Total.png`·`Cycloid_Total.png`, Simple은 `Involute_Stage1.png`·`Cycloid_Stage1.png`)과 **민감도 차트 7종**을 저장하고 Result 패널에 렌더링하며, 비차단(non-blocking) 방식으로 인터랙티브 프리뷰를 연다(완료 즉시 버튼이 재활성화되며, 하단 좌측 진행률 바에 단계별 진행 상황과 소요시간이 실시간 표시된다):

1. `read_parameters()` — GUI 입력값을 모델 객체로 이관
2. `PGS.calc()` — 치수 배치 해·직경·기어비 계산 (§3.2~3.3)
3. `PGS.output()` — 비율·치수 결과 stdout 출력
4. `PGS.checks_run()` — 6종 기하학적 타당성 검사 (§3.6)
5. `finalize_parameters()` — 링기어 전위계수 자동 산출 등 최종 파라미터 확정 (§3.5)
6. 각 기어별 `GPG.calc()` — 6개 기어(또는 Simple은 3개)의 치형 점군 생성 (§3.7)
7. `interference.check_profile_interference()` — 선택된 프로파일(`Involute` / `Cycloid` / `All` 양쪽 모두)에 대해 `Gs1-Gp1`, `Gp1-Gr1`, `Gp2-Gr2`(Wolfrom) 1피치 회전 스윕 이끝 간섭 검사 및 유성기어 상호 이끝 틈새 검사 수행
8. `sensitivity.compute_all_sweeps()` — 민감도 7종 데이터 계산(무부하 역구동 시간, 정지 이탈 토크, μd, μr, 속도, 입력/출력 토크 효율) (§3.8-7)
9. `_save_and_show_run_result("result/")` — `result/`에 `README.md`, 요약 도면 2종, 민감도 PNG/CSV 7쌍을 저장하고 Result 패널에 Markdown으로 렌더링
10. `plot_pgs()` — 선택한 Plot option에 따라 비차단 방식으로 인터랙티브 프리뷰 표시. 운동학적 이끝 간섭에서 `Fail`이 검출되면 최악 위상 확대 검사 창을 자동으로 함께 띄워 간섭 지점을 빨간 점으로 강조 표시

**Animation** 버튼(**Run** 바로 오른쪽)을 누르면 새로운 팝업 창(`animation.py`)이 열리며, 계산된 정확한 속도비에 따라 기어박스 요소 전체(`Gs1`, `Gp1`, `Gr1`, `Carrier`, 3K-Wolfrom의 `Gp2`·`Gr2`)가 실시간으로 애니메이션된다. 구속 모드 전환, 스테이지 필터(`Total` / `Stage1` / `Stage2`), 치형 전환(`Involute` / `Cycloid` / `All`), 재생/일시정지(`Space`), 초기화(`R`), `±5°` 스텝(`←`/`→`), 방향·속도 조절, 피치원·캐리어/마커 토글, 줌/팬 툴바 및 실시간 속도비·RPM·회전각 테이블을 제공한다.

**Tip Check** 버튼을 누르면 계산을 실행하고, 간섭 통과(`OK`) 여부와 관계없이 현재 선택된 모든 프로파일(`Involute`, `Cycloid`, 또는 `All`)의 **최악 위상 확대 이끝 간섭 검사 창**을 즉시 열어 각 물림쌍의 밀착·틈새 상태를 시각적으로 확인할 수 있다. **Save** 시에는 통과 여부와 관계없이 `TipCheck_Involute.png` / `TipCheck_Cycloid.png`도 함께 저장된다.

**Load**를 누르면 **파일 선택 대화상자**가 열리고, 원하는 경로의 **`README.md`** 파일(`Result/README.md` 등)을 고르면 그 파일의 `## Input Parameters` 섹션을 읽어 **UI의 파라미터 입력창을 자동으로 다시 채운다**. 이어서 Run과 동일하게 `read_parameters → run_calc → build_report → plot_pgs`를 수행하므로, 이전에 Save로 저장한 설계를 즉시 불러와 같은 값을 확인·이어서 수정할 수 있다.

> - 입력 파라미터 섹션이 없는 파일을 고르면 경고창이 뜨고 아무것도 바뀌지 않는다. `## Input Parameters` 섹션의 형식은 아래 [Save 결과 파일]의 `Result/README.md` 항목과 동일하다.
> - 보고서에는 링기어 치수가 음수로 기록되므로(`-90.0`), 불러올 때는 입력창이 기대하는 양수 값(`90.0`)으로 자동 변환된다.
> - 단일 `mu_b` 항목만 기록된 구버전 `Result/README.md`를 불러올 경우에도 4개 분리 베어링 입력(`mu_b_in`, `mu_b_p`, `mu_b_c`, `mu_b_out`)에 해당 값이 자동 반영되어 하위 호환된다.
> - `mu_s`·`mu_r`·`T_in` 항목이 없는 구버전 보고서를 불러오면 해당 입력은 정밀 기본값(`0.12` / `0.0015` / `5.0`)으로 초기화된다.

**Save**를 누르면 폴더 선택 대화상자가 열리고, 선택한 폴더 아래에 `Result/`를 만들고 **동일 계산을 재실행**하여 모든 산출물을 저장한다 (저장 중에는 Save 버튼이 비활성화되고 완료 후 다시 활성화된다).

- `Result/README.md` — 보고서 (Result 패널과 동일 내용). Save 시에는 아래의 모든 도면·기어별·민감도 차트 이미지를 본문에 임베드한다
- `Result/model.csv` — 기어·캐리어·축·프레임 치수를 요약한 입력 모델 테이블
- `Result/PGS_Sens_00…06_*.png` — **민감도 차트 7종**(§3.8-7). 각 차트와 동일 이름의 `PGS_Sens_*.csv` 수치 데이터가 함께 저장된다
  - `PGS_Sens_00_NoLoad_BackdriveTorque_Time.png` — 무부하 시 필요 역구동 토크 vs. 시간 (Stribeck 완화 $\mu_s \rightarrow \mu_d$)
  - `PGS_Sens_01_StaticFriction_BreakawayTorque.png` — $\mu_s$ vs. 필요 정·역방향 정지 이탈 토크
  - `PGS_Sens_02_DynamicFriction_Efficiency.png` — $\mu_d$ vs. $\eta_F$ / $\eta_R$ (동적·정적 곡선 동시)
  - `PGS_Sens_03_RollingFriction_Efficiency.png` — $\mu_r$ vs. 효율 (표면조도 기준선 표시)
  - `PGS_Sens_04_Speed_Efficiency_Churning.png` — $n_{s1}$ vs. 효율 및 교반 손실
  - `PGS_Sens_05_InputTorque_Efficiency.png` / `PGS_Sens_06_OutputTorque_Efficiency.png` — 정격 토크 $T_{\text{in,rated}}$ 기준 입력/출력 토크 vs. 효율
- `Result/Involute_*.png`, `Result/Cycloid_*.png`, `Result/All_*.png` — **전체 대상에 대한 치형 도면**
  - 명명 규칙: `{Involute|Cycloid}_` 접두사 + 범위(`Stage1`/`Stage2`/`Total` 또는 기어명 `Gs1`/`Gp1`/`Gr1`/`Gp2`/`Gr2`)
  - `All_*`는 **각 보기**(전체·기어별)별 겹침 도면으로, 3K-Wolfrom은 `All_Total`, `All_Gs1`, `All_Gp1`, `All_Gr1`, `All_Gp2`, `All_Gr2` 6종, Simple은 `All_Stage1`, `All_Gs1`, `All_Gp1`, `All_Gr1` 4종
  - 합계: 3K-Wolfrom은 `Involute_`/`Cycloid_` 각 8개 + `All_` 6개 = **22개**, Simple은 각 4개 + 4개 = **12개**
  - 사이클로이드 기하 생성이 불가능하면(예: 비정수 $Z_{s2}$) 콘솔에 `WARN`을 출력하고 **Cycloid/All 도면만 건너뛴다** (인볼루트 도면·보고서·기어별 결과는 정상 저장).
- `Result/TipCheck_Involute.png`, `Result/TipCheck_Cycloid.png` — 운동학적 1피치 이끝 간섭 검사의 최악 위상 확대 도면 (통과 여부와 무관하게 항상 저장; 사이클로이드 생성 불가 시 `TipCheck_Cycloid.png` 생략)
- `Result/<Gear>/Inputs.csv` — 기어별 가공입력 (Gs1, Gp1, Gr1, [+Gp2, Gr2]; Gs2 제외)
- `Result/<Gear>/{Involute,Cycloid}/` — 프로파일별 FGPG2 결과
  - `Inputs.csv` + `Result.csv`(치형 좌표) + `Result.dxf`(절삭 도면) + `Result1.png`(치형 개수 view) + `Result2.png`(닫힌 치형 view) — `FGPG2_CLI.py <csv> [involute|cycloid]`를 인프로세스로 호출해 생성

### 2.7 Step 6 — 결과 확인 및 반복 수렴

Result 패널(및 저장된 `Result/README.md`)에서 아래를 확인한다. 출력량이 길 때는 `Result` 소제목 행 맨 우측의 **키워드 검색 입력창(`Search:`)**을 활용하면 원하는 항목(`Fail`, `Efficiency`, `mu_lock`, `Gr2` 등)을 빠르게 찾을 수 있다(`Ctrl+F` 포커스, 입력 즉시 대소문자 무시 전체 하이라이트 및 매치 카운터 표시, `Enter`/`▼` 다음 이동, `Shift+Enter`/`▲` 이전 이동, `Esc`/`×` 초기화, `Run` 재실행 시 자동 재검색):

- **Check Geometrical Conditions** — 1단 해석적 검사 6종과 선택 프로파일의 **운동학적 1피치 이끝 간섭 검사(`Kinematic Tip Interference [...]`)** 전부가 통과("OK")될 때까지 Step 2~4의 값을 바꾸며 반복한다.
  - 실패 시의 조정 방향 예시: `Equal Distance` 실패 → $Z_{s1}$·$Z_{r1}$·$N_p$ 조합 변경 / `Planets Interference` 실패 → $N_p$ 축소 또는 유성 치수 $Z_{p1}=(|Z_{r1}|-Z_{s1})/2$ 축소 / `Trimming Interference` 실패 → $|Z_{r1}|-Z_{p1} \ge 16$ 가 되도록 링·유성 치수 차 확대 / `Kinematic Tip Interference` 실패 → `Tip Check` 확대 도면의 빨간 간섭 지점을 확인하여 $A, D, C, B$ 또는 잇수·전위를 조정.
- **Ratio** — 각 단 및 전체 기어비 (§3.4의 정의대로 출력됨)
- **Speed** — 조립 구성별 운전 속도 (Wolfrom 3종 §3.4-e, Simple 2종 §3.4-f)
- **Efficiency & Backdrivability** — 동적 $\mu_d$·정지 $\mu_s$·구름 $\mu_r$ 및 4개 위치별 베어링($\mu_{b,\text{in}}/\mu_{b,p}/\mu_{b,c}/\mu_{b,\text{out}}$, 기하 계수 $k$·유효 직경 $d_b$ 포함), $\zeta_s$, $k_c$, 정격속도 $n_{s1}$ 기준 물림·베어링·기생 손실 내역과 구성별 총 정구동($\eta_F$)·역구동($\eta_R$) 예상 효율, **동적 운전/정지 이탈 두 영역의 결과**, 3단계 상세 역구동 판정(`Good` / `Marginal` / `Self-Locking`, 두 영역의 임계 자가잠금 마찰계수 $\mu_{\text{lock}}$ 포함) 및 최종 2단계 결론(`Possible` / `Not Possible`) (§3.8 참조)
- **Lockup 구성별 효율 및 역구동성 비교 (동적 운전 vs. 정지 이탈)** — 구성별 1행 표(감속비, 두 영역의 $\eta_F$/$\eta_R$, 판정 코드, 두 영역의 $\mu_{\text{lock}}$)와 구성별 상세 불릿, 그리고 통합 **정지 이탈 위험 등급**(`good` / `breakaway_lock` / `breakaway_marginal` / `speed_drag_lock` / `self_locking` / `singular`)을 출력한다 (§3.8-7)
- **손실 상세 분해 (치면 미끄럼·구름 · 4그룹 베어링 · 기생 손실)** — 3개 표: 물림별 분해($\varepsilon_\alpha$, $H_v$, $k_{\text{slide}}$, $k_{\text{roll}}$, 동적/정적 미끄럼 손실, 구름 손실, 동적/정적 메시 효율), 4그룹 베어링($\mu_b$, 유효 직경 $d_b$, 레버리지 $k$, 손실률, 적용 조건), 기생 손실(실·교반·태양 피치 선속도)의 두 영역 비교 (§3.8-7)
- **민감도 분석 차트 7종 (Sensitivity Analysis Charts)** — 7종 스윕의 정량 요약 불릿과 임베드된 차트 이미지 (§3.8-7)
- **Size** — 기어들의 피치원 직경과 치수, 캐리어 반경 (Simple은 1단 3개만)
- **기어별 스펙(### Gs1, Gp1, Gr1, Gp2, Gr2)** — 도면화용 치형 상세 파라미터. 가상 2단 태양기어 `Gs2` 스펙은 보고서에 출력되지 않는다.

**주의**: 2단 태양기어 치수 $Z_{s2}$ 는 캐리어 반경에 맞춰 계산되므로 정수가 아닐 수 있다(예: 15.066667). 이는 실물 제작 시 특수 처리(장여향 전위·비정수 치수 절법 등)가 필요함을 의미하며, 도면화 관점의 기하 참조값이다.

### 2.8 설계 순서 요약 (한 장 요약)

```
감속비 요구치 결정 → Type 선택 → (Np, m1, m2, Zs1·Zr1, 그리고 Wolfrom은 Zp2·Zr2, ns1) 입력
→ 전위·공차등급(e1/e2)·치형 및 손실 파라미터(μd, μs, μr, μb_in/p/c/out, ζs, kc, T_in) 입력 → Run (계산·프리뷰·민감도 차트 7종)
→ 자동: 치수 배치 해(Zp1, Zs2), 기어비, 운전속도, 효율·역구동 판별, 링 전위계수, 치형 도면, 1피치 이끝 간섭 검사
→ 기하 검사 6종 + 운동학적 이끝 간섭 검사 통과 여부 확인 (필요 시 Tip Check로 확대 점검) → 미달이면 입력 변경 후 재실행(반복)
→ 전부 OK면 Save → 선택 폴더에 Result/ 생성 (README.md · model.csv · 도면 PNG · 기어별 CSV·FGPG2 산출물)
→ 이후 이어서 설계할 때는 Load로 이전 Result/README.md 선택 → 파라미터 자동 재입력
→ 헤드리스 재계산·재저장은 CLI PGS_CLI.py <README.md> [SaveAll|SaveOK|SaveMD] 로 (§2.9)
```

### 2.9 명령줄(CLI) 실행 — `PGS_CLI.py`

GUI를 띄우지 않고도 **GUI Save와 동일한 계산·저장**을 수행할 수 있다:

```bash
uv run PGS_CLI.py <README.md> [SaveAll|SaveOK|SaveMD]
```

- `<README.md>` — `## Input Parameters` 섹션을 가진 마크다운 파일 경로(예: `Result/README.md`). 이 섹션에서 Type·치수·전위·DIN 3967 공차등급(e1/e2) 등을 읽어 GUI `Run`과 동일한 계산을 수행한다.
- `SaveAll`(기본값) 또는 **argument 생략** — 계산 결과(`README.md` 보고서 · `Involute_*/Cycloid_*/All_*.png` 도면 · `PGS_Sens_*.png`/`.csv` 민감도 7종)와 개별 기어 폴더(`Gs1`/`Gp1`/`Gr1`[·`Gp2`/`Gr2`] + `Involute`·`Cycloid` 산출물)를 `<README.md>`와 **같은 폴더**에 저장한다. 저장 구조는 GUI Save와 동일하다.
- `SaveOK` — 새로 계산된 `## Check Geometrical Conditions`에 **"Fail" 상태가 하나라도 있으면 계산 결과·생성 파일을 저장하지 않는다**.
- `SaveMD` — `SaveOK`처럼 검사에 **"Fail"이 하나라도 있으면 아무것도 저장하지 않는다**. 검사가 **전부 "OK"인 경우에만 `README.md` 보고서 하나만** 저장하고, PNG 도면·기어별 폴더 등 나머지 파일은 저장하지 않는다.
- 저장되는 `README.md` 이름이 입력 파일과 같으면(`input.md` 외, 파일명이 `README.md`인 경우) **입력 보고서를 재생성 결과로 덮어쓴다**는 점에 유의한다.

---

## 3. 핵심 알고리즘과 이론

### 3.1 기호 정리

| 기호 | 의미 | 기호 | 의미 |
|------|------|------|------|
| $Z_{s1}, Z_{p1}, Z_{r1}$ | 1단 태양·유성·링 치수 ($Z_{r1}<0$: 내치) | $m_1, m_2$ | 1·2단 모듈 |
| $Z_{s2}, Z_{p2}, Z_{r2}$ | 2단 태양·유성·링 치수 ($Z_{r2}<0$: 내치) | $N_p$ | 유성기어 개수 |
| $d_{s}, d_{p}, d_{r}$ | 각 기어 피치원 직경 ($=mZ$) | $d_c$ | 캐리어(피치) 직경 |
| $x$ | 전위계수 | $\alpha_0$ | 압력각, $a_0=\alpha_0\,[\text{rad}]$ |
| $A, D, C, E$ | 임의 높이·깊이·호브선단·치선단 계수 | $\mu_d, \mu_s, \mu_r$ | 치면 동적·정지 미끄럼, 구름 마찰계수 |
| $\varepsilon_\alpha, H_v$ | 정면 물림률, 치면 손실 계수 | $\eta_F, \eta_R$ | 정구동(Forward)·역구동(Reverse) 예상 효율 |
| $\mu_b, \zeta_s, k_c$ | 베어링 마찰·실 손실·교반 손실(@1000 rpm) 계수 | $d_{\text{pin}}, v_{t,s1}$ | 유성 핀 직경 [mm], 태양기어 피치선속도 [m/s] |
| $\mu_{\text{lock}}$ | 임계 자가잠금 마찰계수 (영역별 산출) | $T_{\text{in,rated}}$ | 입력축 정격 토크 [Nm] (민감도 부하 기준) |

### 3.2 치수 배치 해 (Teeth Layout Solver) — `PGS.calc()`

두 링 치수 $Z_{r1}$, $Z_{r2}$ 는 **독립 입력 변수**이며, 프로그램은 이로부터 나머지 치수를 결정한다. 정수 치수를 보장하기 위해 입력 링 치수도 반올림하여 사용한다.

**(1) 등거리 조건 (1단)** — 유성기어 중심이 캐리어 위에 있으려면:

```math
\begin{gathered}
|Z_{r1}| = Z_{s1} + 2Z_{p1}\\[6pt]
\Longrightarrow\quad Z_{p1} = \frac{|Z_{r1}| - Z_{s1}}{2}
\end{gathered}
```

즉 1단 유성 치수 $Z_{p1}$ 은 $Z_{s1}$, $Z_{r1}$ 에서 자동 결정된다.

**(2) 캐리어 직경** — 캐리어 직경은 1단 외접 물림의 운용 중심거리로 결정된다 (§3.3 참조). 2단 링기어는 이 캐리어 위에서 유성2와 맞물리며, 입력한 $Z_{r2}$ 와 표준 피치원이 정확히 맞지 않는 잔여 물림 오차는 **§3.5의 자동 링 전위($x_{r2}$)로 흡수**된다.

**(3) 2단 태양기어** — 2단 태양기어는 캐리어 반경 위의 자리에서 결정된다: $d_{s2} = d_c - d_{p2}$, $Z_{s2} = d_{s2}/m_2$.

> 프로그램 상에서 내치 기어는 부호 음수로 관리되므로 `self.zr1 = -floor(abs(zr1_input) + 0.5)` 형태이다. 두 링 치수를 독립 입력으로 두면 등간 배치·조립 조건에 맞지 않는 조합일 수 있으므로, 통과 여부는 §3.6의 검사에서 드러난다.

### 3.3 기어 직경과 캐리어

표준 피치원 직경:

```math
\begin{aligned}
d_{s1} &= m_1 Z_{s1},\\
d_{p1} &= m_1 Z_{p1},\\
d_{r1} &= m_1 |Z_{r1}|
\end{aligned}
```

**캐리어 직경**은 전위된 태양–유성 외접 물림의 운용 중심거리(선형 모델)로 계산:

```math
\boxed{
\begin{aligned}
d_c &= d_{s1} + d_{p1} + 2 m_1 (x_{s1} + x_{p1})\\
   &= m_1 (Z_{s1} + Z_{p1}) + 2 m_1 (x_{s1} + x_{p1})
\end{aligned}
}
```

즉, 전위 합 $(x_{s1}+x_{p1})$ 만큼 캐리어 반경이 선형적으로 밀려난다. 이는 생성기(GPG/CPG)가 그리는 오프셋 원 반경 $m\,(Z/2 + x)$ 와 일치하는 모델이다.

2단에서는 유성2가 캐리어에 고정되므로 거꾸로 태양2를 결정:

```math
\begin{aligned}
d_{p2} &= m_2 Z_{p2}, & d_{s2} &= d_c - d_{p2},\\[2pt]
Z_{s2} &= \frac{d_{s2}}{m_2}, & d_{r2} &= m_2 |Z_{r2}|
\end{aligned}
```

### 3.4 기어비 (Ratio) — Willis 속도 해석

유성기어장치의 속도 관계는 캐리어 기준 상대 회전(Willis 식)으로 쓴다. 외접쌍은 반대방향, 내접쌍은 같은 방향으로 상대 회전한다. 프로그램이 사용하는 3개의 기본 스칼라:

```math
\begin{aligned}
g_{p1s} &= \frac{d_{p1}}{d_{s1}} = \frac{Z_{p1}}{Z_{s1}}, &&(\text{태양1–유성1})\\[2pt]
g_{r2p2} &= \frac{d_{r2}}{d_{p2}} = \frac{Z_{r2}}{Z_{p2}}, &&(\text{유성2–링2})
\end{aligned}
```

```math
\begin{aligned}
l_1 &= \frac{d_{r1}}{d_{s1}} = \frac{Z_{r1}}{Z_{s1}},\\[2pt]
l_2 &= \frac{d_{r1}\,d_{p2}}{d_{r2}\,d_{p1}} = \frac{Z_{r1}\,Z_{p2}}{Z_{r2}\,Z_{p1}}
\end{aligned}
```

#### (a) 링2 고정, 캐리어 출력 ($i_1$) — `g1`

링2 고정 $\Rightarrow n_{p1}-n_c = -\dfrac{Z_{r2}}{Z_{p2}} n_c$. 1단 외접 관계 $n_{p1}-n_c = -\dfrac{1}{g_{p1s}}(n_s - n_c)$ 와 연립하면:

```math
\begin{gathered}
n_{s1} = \left(1 + g_{r2p2}\, g_{p1s}\right) n_c\\[4pt]
\boxed{i_1 = 1 + g_{r2p2}\, g_{p1s}}
\end{gathered}
```

#### (b) 캐리어 고정, 링2 출력 ($i_2$) — `g2`

$n_c = 0$ 이므로 1단 외접과 2단 내접을 순차 적용:

```math
\begin{gathered}
\frac{n_{r2}}{n_{s1}} = -\frac{Z_{s1}}{Z_{p1}}\cdot\frac{Z_{p2}}{Z_{r2}}
= -\frac{1}{g_{p1s}\, g_{r2p2}}\\[4pt]
\boxed{i_2 = -\,g_{r2p2}\, g_{p1s}}
\end{gathered}
```

#### (c) 3K 동작: 캐리어 자유, 링1 고정, 링2 출력 ($i_{3K}$) — `g22`

링1 고정($n_{r1}=0$)인 1단 내접 물림에서 $n_{p1}-n_c = -\dfrac{Z_{r1}}{Z_{p1}} n_c$.

이것을 1단 외접식에 대입하면 $n_{s1} = (1+l_1)\,n_c$.

2단 내접 물림 $n_{r2} = n_c + \dfrac{Z_{p2}}{Z_{r2}}\left(n_{p1}-n_c\right) = (1 - l_2)\, n_c$.

두 식에서 $n_c$ 를 소거:

```math
\boxed{
\begin{gathered}
i_{3K} = \frac{n_{s1}}{n_{r2}} = \frac{1 + l_1}{1 - l_2},\\[4pt]
\big(l_2 > 1\ \text{이면 회전방향이 반전되어}\ -\frac{1+l_1}{|1-l_2|}\big)
\end{gathered}
}
```

$l_2 \to 1$ 로 갈 때 감속비가 발산하므로, **감속비의 크기는 두 링기어의 치수 차 $|Z_{r1}| - |Z_{r2}|$ 로 $l_2$ 를 1에 가깝게 하는 정도로 조절**된다. 치수 차는 독립 입력 $Z_{r1}$, $Z_{r2}$ 로 직접 조절한다. 결과는 기약분수(예: `58.5 = 117/2`)로도 출력된다.

#### (d) Simple 타입의 경우 — `g3`, `g4`

```math
\begin{aligned}
i_{\text{carrier}} &= 1 - \frac{Z_{r1}}{Z_{s1}},\\[2pt]
i_{\text{ring}} &= -\frac{|Z_{r1}|}{Z_{s1}}
\end{aligned}
```

多단 직렬 시 각 단 기어비의 거듭제곱으로 총비가 계산되어(1·2·3단) 함께 표시된다.

#### (e) 운전 속도 산출 [rpm] — Speed 블록 3종 (Wolfrom, `n_*` 속성)

입력 회전수 $n_{s1}$ [rpm] 이 주어지면, 지배 조건(어느 요소를 고정하고 어느 요소를 출력하는가)에 따라 세 가지 조립 구성의 실제 회전속도가 결정된다. 모든 블록의 값은 `Gs1` 입력 방향 기준 $+/-$ 로 표기된다.

**A. Type-3K : Carrier Free, Ring2 Output (링1 고정):**

```math
\boxed{
\begin{gathered}
n_c = \frac{n_{s1}}{1 + l_1},\\[2pt]
n_{p} = n_c\left(1 - \frac{|Z_{r1}|}{Z_{p1}}\right),\\[2pt]
n_{r1} = n_c + \frac{Z_{p1}}{|Z_{r1}|}\,(n_{p} - n_c) \equiv 0,\\[2pt]
n_{r2} = (1 - l_2)\, n_c
\end{gathered}
}
```

**B. Ring2 Fixed, Carrier Output (기어비 $g_1$ 구성):**

```math
\boxed{
\begin{gathered}
n_c = \frac{n_{s1}}{g_1},\\[2pt]
n_{p} = n_c\,(1 - g_{r2p2}),\\[2pt]
n_{r1} = n_c\left(1 - \frac{Z_{p1}}{|Z_{r1}|}\,g_{r2p2}\right),\\[2pt]
n_{r2} \equiv 0
\end{gathered}
}
```

**C. Carrier Fixed, Ring2 Output (기어비 $g_2$ 구성):**

```math
\boxed{
\begin{gathered}
n_c \equiv 0,\\[2pt]
n_{p} = -\frac{n_{s1}}{g_{p1s}},\\[2pt]
n_{r1} = \frac{Z_{p1}}{|Z_{r1}|}\,n_{p},\\[2pt]
n_{r2} = \frac{n_{p}}{g_{r2p2}} = \frac{n_{s1}}{g_2}
\end{gathered}
}
```

- **유성기어(`Gp1`, `Gp2`, 일체)**: 고정 링 위를 걸어가는 관계로 인해 B·C·A 구성 모두에서 **입력과 반대 방향(−)으로 회전**한다.
- **고정 요소**: 각 구성의 지배부(링1 또는 링2 또는 캐리어)는 항상 $+0$ [rpm] 으로 산출·검산되며, 구속조건에서 벗어나는 나머지 자유 요소(예: B 구성의 링1)는 유속(idling) 속도를 가진다.
- **검산**: A에서 $n_{r2}=n_{s1}/i_{3K}$, B에서 $n_c=n_{s1}/g_1$, C에서 $n_{r2}=n_{s1}/g_2$ — 감속비 정의와 자동 일치하며, 세 구성 모두 1단 외접·1단 내접·2단 내접의 Willis 항등식을 만족한다.

#### (f) Simple 타입의 운전 속도 [rpm] — Speed 블록 2종 (`n_*` 속성)

Simple은 1단 구조이므로 Speed 블록이 **2가지** 출력된다 (예시 입력 `Zr1=36, Zs1=12, ns1=1000` 부호 포함).

**① Carrier Fixed, Ring1 Output (스타 트레인, `n_c ≡ 0`):**

```math
\boxed{
\begin{gathered}
n_s = n_{s1},\quad n_c \equiv 0,\\[2pt]
n_{p} = -\frac{n_{s1}}{g_{p1s}},\\[2pt]
n_{r} = \frac{Z_{p1}}{|Z_{r1}|}\,n_{p}
\end{gathered}
}
```

**② Ring1 Fixed, Carrier Output (고전 감속, `n_r ≡ 0`):**

```math
\boxed{
\begin{gathered}
n_s = n_{s1},\quad n_r \equiv 0,\\[2pt]
n_c = \frac{n_{s1}}{g_3},\\[2pt]
n_{p} = n_c\left(1 - \frac{|Z_{r1}|}{Z_{p1}}\right)
\end{gathered}
}
```

- **검산**: ①은 $n_r = n_{s1}/g_4$, ②는 $n_c = n_{s1}/g_3$ 로 감속비 정의와 자동 일치한다.
- 예: `Zr1=36, Zs1=12, ns1=1000` → ① `+1000 / +0 / −333.333 / −1000 [rpm]` (Gs1/Carrier/Gr1/Gp1), ② `+1000 / +250 / +0 / −500 [rpm]`.

### 3.5 링기어 전위계수 자동 산출 (무백래시 내접 보정) — `_ring_shift_factor()`

입력한 링 치수($Z_{r1}$, $Z_{r2}$)가 반올림되어 정수로 확정되고, 이 정수 링 치수가 전위된 실제 캐리어 반경과 맞지 않는 잔여 불일치가 남는다. 이를 **링기어 전위 $x_r$ 로 흡수**하여 플랭크 여유 없는 내접 물림을 만든다.

운용 압력각 $\alpha'$ 는 중심거리 조건으로부터:

```math
\cos\alpha' = \frac{m \cos\alpha_0\, (Z_r - Z_p)}{d_c}
```

운용 피치점에서 치두께(유성 치가 링 치홈을 정확히 채움)를 일치시키면:

```math
\boxed{
\begin{gathered}
x_r = \frac{(Z_r - Z_p)\,\big(\mathrm{inv}\,\alpha_0 - \mathrm{inv}\,\alpha'\big)}{2\tan\alpha_0} - x_p,\\[4pt]
\mathrm{inv}\,\alpha \equiv \tan\alpha - \alpha
\end{gathered}
}
```

의도적으로 백래시는 보상하지 않으므로, DIN 3967 공차등급에서 산출된 백래시 계수 $B$(§3.10)가 그대로 플랭크 여유로 작동한다.

또한 링기어의 **작도용 운용 피치원 반경**은 유성기어 쪽에서부터:

```math
r_{r,\text{pitch}} = \frac{d_c}{2} + m\left(\frac{Z_p}{2} + x_p\right)
```

2단 태양기어의 전위는 $x_{s2} = -x_{p2}$ 로 자동 설정된다. 전위 합이 0이므로 표준 중심거리 $m(Z_{s2}+Z_{p2})/2 = (d_c-d_{p2})/2$ 가 그대로 성립하며, 이는 $d_{s2}=d_c-d_{p2}$ 배치와 정확히 맞물린다.

### 3.6 기하학적 타당성 검사 (6종) — `PGS.checks_run()`

압력각이 표준 20°가 아니면 간섭류 검사는 "No Check (Non-Standard)"가 된다.

**(1) 연속 물림 조건 (Non-Factorizing, 소음 관련 — 필수 아님)**

```math
Z_{s1} \bmod N_p \ne 0 \;\wedge\; |Z_{r1}| \bmod N_p \ne 0
```

동일한 치가 동시에 여러 물림에 걸리는 것을 피해 소음·진동에 유리하다.

**(2) 등간 배치 조건 (Equal Distance / 조립 조건)**

```math
(Z_{s1} - Z_{r1}) \bmod N_p = 0
```

**(3) 유성기어 상호 간섭 조건 (Non-Overlap)** — 이웃 유성기어 치 끝이 서로 닿지 않아야 한다. 유성기어 외경 계수 1($r_a = m(Z_p/2+1)$)과 $\sin$ 기하로부터:

```math
N_p < \frac{\pi}{\arcsin\!\left(\dfrac{Z_{p1}+2}{Z_{p1}+Z_{s1}}\right)}
```

**(4) 인볼루트 간섭 조건 (Involute Interference)** — 내접쌍에서 유성 치 끝이 링 플랭크의 인볼루트부를 침범하지 않아야 한다. 한계 치수:

```math
\begin{gathered}
\tau(Z_p) = \frac{(Z_p \sin\alpha_0)^2 - 4}{2 (Z_p \sin\alpha_0)^2 - 4},\\[4pt]
\text{조건: }\quad |Z_{r}| \ge \tau(Z_p)
\end{gathered}
```

**(5) 트리밍 간섭 조건 (Trimming Interference)** — 링기어 립(rim) 두께 확보:

```math
|Z_{r}| - Z_{p} \ge 16
```

**(6) 정수 치수 조건**

```math
Z_{s1}, Z_{p1}, Z_{r1} \in \mathbb{Z}
```

검사는 1단(공유 캐리어 상의 실물 기어)에 대해서만 수행된다. 두 링 치수를 독립 입력으로 둔 경우 등간 배치·조립 조건 등이 어긋날 수 있으므로, 이 검사 결과를 보고 입력 조합을 수정한다. 2단 기어($Z_{r2}$-내접)의 기하 성립 여부는 §3.5의 링 전위 산출 과정에서 드러난다.

### 3.7 인볼루트 치형 생성 알고리즘 — `GPG.py`

기어 하나의 치형은 5개 세그먼트(외호弧 → 치끝 라운드 → 인볼루트 → 루트 필렛 트로코이드 → 루트 호弧)를 연결해 만든다.

**(1) 기준 원들**

```math
\begin{aligned}
r_b &= \tfrac{mZ}{2}\cos\alpha_0, &&(\text{기원})\\[2pt]
r_p &= m\!\left(\tfrac{Z}{2}+x\right), &&(\text{피치})\\[2pt]
r_a &= m\!\left(\tfrac{Z}{2}+x+A\right),\\[2pt]
r_f &= m\!\left(\tfrac{Z}{2}+x-D\right)
\end{aligned}
```

**(2) 인볼루트 곡선** — 매개변수 $t$ 에 대해:

```math
\begin{aligned}
r(t) &= r_b\sqrt{1+t^2},\\[2pt]
\varphi(t) &= \alpha_{is} + t - \arctan t
\end{aligned}
```
```math
\begin{gathered}
(X, Y) = \big(r(t)\cos\varphi(t),\; r(t)\sin\varphi(t)\big),\\[2pt]
t \in [\theta_{is},\ \theta_{ie}]
\end{gathered}
```

인볼루트 시작각(치두께·전위·백래시를 반영):

```math
\alpha_{is} = a_0 + \frac{\pi}{2Z} + \frac{B}{Z\cos a_0}
- \left(1+\frac{2x}{Z}\right)\tan a_0
```

매개변수 범위는 루트 쪽 $\theta_{is}$ (호브 선단 반경 $C$, 전위 $x$, 임의 깊이 $D$ 포함식)부터 치끝 쪽 $\theta_{ie}$ (임의 높이 $A$, 치끝 반경 $E$ 포함식)까지:

```math
\begin{aligned}
\theta_{is} &= \tan a_0 + \frac{2\big(C(1-\sin a_0) + x - D\big)}{Z\cos a_0 \sin a_0},\\[2pt]
\theta_{ie} &= \frac{2E}{Z\cos a_0} + \sqrt{\left(\frac{Z+2(x+A-E)}{Z\cos a_0}\right)^2 - 1}
\end{aligned}
```

**(3) 치끝 라운드(E)** — 인볼루트 끝점과 외호상 끝점 $(x_e, y_e)$ 을 반경 $mE$ 의 원호로 연결:

```math
\begin{gathered}
x_e = m\left(\tfrac{Z}{2}+x+A\right)\cos\alpha_e,\\[2pt]
y_e = m\left(\tfrac{Z}{2}+x+A\right)\sin\alpha_e
\end{gathered}
```

라운드가 인볼루트·외호 교점을 넘지 않도록 $E$ 값을 자동 트림하는 보정이 들어 있다.

**(4) 루트 필렛(트로코이드, C)** — 호브 선단이 만드는 트로코이드 궤적:

```math
\begin{gathered}
\begin{aligned}
X &= m\Big[\big(\tfrac{Z}{2}+x-D+C\big)\cos\theta + \tfrac{Z}{2}\,\theta \sin\theta - C\cos(\theta_s + \theta)\Big]\\
Y &= m\Big[\big(\tfrac{Z}{2}+x-D+C\big)\sin\theta - \tfrac{Z}{2}\,\theta \cos\theta - C\sin(\theta_s + \theta)\Big]
\end{aligned}\\[6pt]
\theta \in [0,\ \theta_{te}]
\end{gathered}
```

**(5) 치 배열** — 반쪽 치형을 $y$ 축 미러링으로 완성하고, 치 하나를 $x$ 축에 정렬(정렬각 $\pi/2-\pi/Z$)한 뒤, 피치각만큼씩 회전 복사:

```math
\begin{aligned}
\Delta\theta &= \frac{2\pi}{Z},\\[2pt]
P_i &= R(-i\,\Delta\theta)\, P_{\text{tooth}}, \quad i = 0,\, \ldots,\, Z-1
\end{aligned}
```

**(6) 내접(링) 기어 관례** — `teeth < 0` 이면 치수·전위·백래시 부호를 반전하고 임의 높이↔깊이, 호브선단↔치선단 계수를 서로 교환하여 같은 수식으로 내치형을 생성한다. 위치는 $(x_0, y_0)$ 평행이동 + `rotate_angle` 회전으로 배치되며, 유성기어에는 $y_0 = d_c/2$ 가 부여된다.

**(7) 사이클로이드 대안 — `CPG.py`**

인볼루트 대신 **사이클로이드 치형**을 생성하는 `GPG`와 동일 인터페이스의 교체 모듈이다. 사이클로이드 기어의 플랭크는 피치원에 접하는 **굴림원(rolling circle)**이 피치원 위를 굴러갈 때, 그 원 위의 한 점이 그리는 곡선——외사이클로이드(epicycloid)와 내사이클로이드(hypocycloid)——으로 구성된다. 인볼루트와 달리 압력각이 일정하지 않으며, 롤각에 따라 순간 압력각이连续적으로 변하는 것이 본질적인 차이이다.

#### (7-a) 기준 원과 설계 파라미터

```math
\begin{aligned}
r_p &= m\!\left(\frac{Z}{2}+X\right), &&(\text{피치원 반경})\\[4pt]
r &= \frac{g_m\,m}{2}, &&(\text{굴림원 반경; } g_m = \texttt{gen\_ratio})\\[4pt]
r_{tip} &= r_p + A\,m, &&(\text{어덴덤(이끝) 원 반경})\\[4pt]
r_{root} &= r_p - D\,m, &&(\text{디덴덤(이뿌리) 원 반경})\\[4pt]
\rho_E &= E\,m, &&(\text{치끝 라운드 반경})\\[4pt]
\rho_C &= C\,m, &&(\text{루트 라운드 반경})
\end{aligned}
```

단, `design.py`의 `finalize_parameters()`는 1단(`Gs1`, `Gp1`, `Gr1`)과 2단(`Gp2`, `Gr2`)이 각 단에서 동일한 원주 피치를 공유하도록 **운용 모듈 기반 피치원 반경** $r_p = m_w |Z| / 2$ (§3.7-(7-e) 참조)을 주입해 우선 사용한다. 굴림원 반경 $r$ 은 외측·내측 플랭크 모두 동일한 값을 사용한다.

기하 성립 조건:

```math
\begin{gathered}
r_{root} > 0 \quad\Longrightarrow\quad Z + 2X > 2D,\\[3pt]
r_p > r \quad\Longrightarrow\quad g_m < Z + 2X,\\[3pt]
r_{tip} \le r_p + 2r, \qquad r_{root} \ge r_p - 2r
\end{gathered}
```

조건을 만족하지 못하면 `ValueError`가 발생한다(예: 창성원이 너무 큽니다).

#### (7-b) 외사이클로이드(Epicycloid) — 어덴덤 플랭크(Addendum Flank)

반경 $r$ 의 굴림원이 피치원 $r_p$ 의 **바깥쪽**을 굴러갈 때, 굴림원 위의 생성점 $P$ 가 그리는 곡선이다. 롤각 $\varphi$ ($\varphi=0$ 에서 생성점은 피치점 $(r_p,\,0)$ 에 위치)에 대하여 **캐리어 각도** $A$ 가 먼저 결정된다:

```math
A = \frac{r\,\varphi}{r_p}
```

이것은 굴림원의 중심이 피치원 중심을 따라 도는 각도이다. 생성점의 직교 좌표는:

```math
\boxed{
\begin{aligned}
X_{epi}(\varphi) &= (r_p + r)\cos A - r\cos(A + \varphi)\\[4pt]
Y_{epi}(\varphi) &= (r_p + r)\sin A - r\sin(A + \varphi)
\end{aligned}
}
```

**기하적 의미**: 첫 번째 항 $(r_p+r)(\cos A,\,\sin A)$ 는 굴림원 중심의 궤적이고, 두 번째 항 $-r(\cos(A+\varphi),\,\sin(A+\varphi))$ 는 굴림원 중심에서 생성점까지의 상대 위치벡터이다. $\varphi$ 가 증가하면 곡선은 반시계 방향으로 피치원 바깥쪽으로 확장된다.

피치점에서의 접선은 수직($y$축 방향)이며, $\varphi$ 가 작을 때 곡선은 거의 수직으로 뻗다가 $\varphi$ 가 커질수록 외측으로 휘어진다. 이는 인볼루트의 기원 원에서의 전개와 근본적으로 다른 거동이다.

**원곡선 반지름** — 롤각 $\varphi$ 에서 원점에서의 거리:

```math
\rho_{epi}(\varphi) = \sqrt{(r_p+r)^2 + r^2 - 2r(r_p+r)\cos\varphi}
```

#### (7-c) 내사이클로이드(Hypocycloid) — 디덴덤 플랭크(Dedendum Flank)

반경 $r$ 의 굴림원이 피치원 $r_p$ 의 **안쪽**을 굴러갈 때의 곡선이다. 캐리어 각도는 동일하게 $A = r\varphi/r_p$ 이나, 생성점의 좌표는 부호가 반전된다:

```math
\boxed{
\begin{aligned}
X_{hypo}(\varphi) &= (r_p - r)\cos A + r\cos(\varphi - A)\\[4pt]
Y_{hypo}(\varphi) &= -(r_p - r)\sin A + r\sin(\varphi - A)
\end{aligned}
}
```

$\varphi$ 가 증가하면 곡선은 시계 방향으로 피치원 안쪽으로 수축된다. 피치점($\varphi=0$)에서 외사이클로이드와 **공통 접점**을 가지며, 이 접점에서 두 곡선은 피치원에 접한다——이것이 사이클로이드 기어의 **콩주(conjugate)** 동작이 성립하는 근본 이유이다.

**원곡선 반지름**:

```math
\rho_{hypo}(\varphi) = \sqrt{r_p^2 - 4r(r_p-r)\sin^2\!\frac{\varphi}{2}}
```

#### (7-d) 롤각 한계 — 플랭크의 끝점 결정

각 플랭크는 어덴덤 원($r_{tip}$) 또는 디덴덤 원($r_{root}$)에 닿을 때까지 생성된다. 이 교차점에서의 롤각은 피타고라스/코사인 법칙의 닫힌 해(closed-form)로 구한다.

**어덴덤 플랭크(Addendum Flank) → 이끝원 교차** ($\varphi_{tip}$):

외사이클로이드의 원곡선 반지름이 $r_{tip}$ 과 같아지는 조건으로부터:

```math
\boxed{
\cos\varphi_{tip} = \frac{(r_p+r)^2 + r^2 - r_{tip}^2}{2r(r_p+r)}
}
```

이것은 빗변 $r_p+r$, $r$, $r_{tip}$ 으로 구성된 삼각형에서 코사인 법칙을 적용한 결과이다.

**디덴덤 플랭크(Dedendum Flank) → 이뿌리원 교차** ($\varphi_{root}$):

내사이클로이드의 원곡선 반지름이 $r_{root}$ 과 같아지는 조건으로부터:

```math
\boxed{
\sin^2\!\frac{\varphi_{root}}{2} = \frac{r_p^2 - r_{root}^2}{4r(r_p-r)}
}
\quad\Longrightarrow\quad
\varphi_{root} = 2\arcsin\sqrt{\frac{r_p^2-r_{root}^2}{4r(r_p-r)}}
```

#### (7-e) 운용 모듈 기반 피치원 통일, 치두께 및 백래시

사이클로이드 기어는 맞물리는 기어들이 **동일한 원주 피치**를 가져야 의도하지 않은 치면 틈새 없이 공액(conjugate) 맞물림이 성립한다. 전위 $X$ 로 인해 캐리어 중심거리 $a_w = d_c/2$ 가 변하면, 각 단의 운용 모듈 $m_w$ 로 피치원 반지름을 잇수비대로 통일한다:

```math
\begin{aligned}
m_{w1} &= \frac{d_c}{Z_{s1} + Z_{p1}}, &
r_{w,s1} &= \frac{m_{w1} Z_{s1}}{2},\quad
r_{w,p1} = \frac{m_{w1} Z_{p1}}{2},\quad
r_{w,r1} = \frac{m_{w1} |Z_{r1}|}{2},\\[4pt]
m_{w2} &= \frac{d_c}{|Z_{r2}| - Z_{p2}}, &
r_{w,p2} &= \frac{m_{w2} Z_{p2}}{2},\quad
r_{w,r2} = \frac{m_{w2} |Z_{r2}|}{2}
\end{aligned}
```

이때 피치원에서의 **치 반각(half tooth-pitch angle)**과 **잇홈 중심각($\theta_{\text{space}}$)**은:

```math
\boxed{
t_{half} = \frac{\pi/2 - B}{Z}, \qquad
\theta_{\text{space}} = t_{half} - \frac{\pi}{Z} = -\frac{\pi/2 + B}{Z}
}
```

운용 피치원에서의 **원호 치두께(circular tooth thickness)**와 **잇홈 폭(space width)**은:

```math
s_p = 2\,t_{half}\,r_w = \left(\frac{\pi}{2} - B\right) m_w, \qquad
w_p = \frac{2\pi r_w}{Z} - s_p = \left(\frac{\pi}{2} + B\right) m_w
```

- **핵심 성질**: 1단(`Gs1`·`Gp1`·`Gr1`)과 2단(`Gp2`·`Gr2`)이 각각 동일한 원주 피치 $\pi m_w$ 를 공유하므로, 전위 $X$ 와 무관하게 $B=0$ 일 때 치두께와 잇홈 폭이 정확히 일치하여($s_p = w_p = \pi m_w/2$) 의도하지 않은 치면 Gap이 발생하지 않는다.
- 반쪽 치형이 $\theta_{\text{space}} = t_{half} - \pi/Z$ 부터 $+t_{half}$ 까지 정확히 반 피치($\pi/Z$)를 차지하므로, 미러링 후 인접 치들이 이뿌리원 위에서 누락·직선 단락 없이 매끄럽게 이어진다.

#### (7-f) 치끝·루트 라운드 — 접선 필렛

치끝과 루트에는 각각 반경 $\rho_E = Em$, $\rho_C = Cm$ 의 원호 라운드가 연결된다. 라운드의 중심은 해당 원(어덴덤/디덴덤)에서 라운드 반경만큼 안쪽으로 들어간 원 위에 놓인다:

```math
\begin{aligned}
\text{치끝 라운드 중심 반지름: } & r_{tip} - \rho_E,\\[2pt]
\text{루트 라운드 중심 반지름: } & r_{root} + \rho_C
\end{aligned}
```

라운드는 플랭크 곡선과 해당 원에 **공통 접선(tangent)** 으로 연결된다. 구체적으로, 플랭크 위의 점 $P_i$ 에서의 접선 단위벡터 $\hat{d}_i$ 로부터 법선 $\hat{n}_i = (-d_{i,y},\,d_{i,x})$ 를 구하고, 라운드 중심 $C_i = P_i + \rho\,\hat{n}_i$ 를 놓은 뒤, $C_i$ 가 중심 반지름 원 위에 놓이는 위치에서 접점을 찾는다:

```math
\begin{aligned}
C &= P_i + \rho\,\hat{n}_i,\\[2pt]
\|C\| &= r_{tip} - \rho_E \quad(\text{치끝}), \qquad
\|C\| = r_{root} + \rho_C \quad(\text{루트})
\end{aligned}
```

라운드 반경이 치 형상에 너무 커서 접점이 치 중심선을 넘으면, `_fit_round()` 가 반경을 85%씩 자동 축소하여 유효한 라운드를 생성한다.

#### (7-g) 반쪽 치형 조립과 전체 치 배열

1. **반쪽 치형(half tooth)** — 루트 호 → 루트 라운드 → 내사이클로이드 → 외사이클로이드 → 치끝 라운드 → 치끝 호의 순서로 세그먼트를 연결한다. 이는 실제 잇홈 중심($\theta_{\text{space}} = t_{half} - \pi/Z$)에서 치 중심($\theta = +t_{half}$)까지의 정확히 반 피치($\pi/Z$) 점군이다.

2. **미러링** — 반쪽 치형을 치 중심선(각도 $t_{half}$)을 기준으로 $y$축 미러링하여 완전한 치형을 만든다. 미러 변환:

```math
\begin{pmatrix} X' \\ Y' \end{pmatrix}
= \begin{pmatrix} \cos 2t_{half} & \sin 2t_{half} \\[2pt]
                  \sin 2t_{half} & -\cos 2t_{half} \end{pmatrix}
\begin{pmatrix} X \\ Y \end{pmatrix}
```

3. **정렬(alignment)** — 완성된 치형을 $x$축에 정렬하기 위해 $\texttt{align\_angle} = \pi/2 - t_{half}$ 만큼 회전한다:

```math
\begin{pmatrix} X'' \\ Y'' \end{pmatrix}
= R(\texttt{align\_angle})\,
\begin{pmatrix} X' \\ Y' \end{pmatrix}
```

4. **전체 치 배치** — 피치각 $\Delta\theta = 2\pi/Z$ 간격으로 $Z$개의 치를 회전 복사한다. 각 치 $i$ 의 회전 각도는 $-i\,\Delta\theta$ 이다:

```math
P_i = R(-i\,\Delta\theta)\,P_{\text{tooth}}, \qquad i = 0,\,1,\,\ldots,\,Z-1
```

인접 치는 순서를 뒤집어(reversed) 연결함으로써, 잇홈 바닥에서 자연스럽게 이어지는 **단일 폐곡선(closed loop)** 점군이 형성된다. matplotlib 도면에서 시작점–끝점 사이의 심(seam)이 끊겨 보이지 않는 이유이다.

#### (7-h) 내접(링) 기어 관례와 좌표 이동

`teeth < 0` 인 내치 기어는 `_apply_internal_convention()`에서 다음 변환을 거친다:

```math
Z \leftarrow |Z|,\quad X \leftarrow -X,\quad B \leftarrow -B,\quad
A \leftrightarrow D,\quad C \leftrightarrow E
```

이로써 외치와 동일한 수식으로 내치형을 생성할 수 있다. 최종적으로 기어 중심을 $(x_0,\,y_0)$ 만큼 평행이동하고 `rotate_angle` 만큼 회전하여 배치한다:

```math
\begin{pmatrix} X_{final} \\ Y_{final} \end{pmatrix}
= R(\texttt{rotate\_angle})\,
\begin{pmatrix} X_{all} \\ Y_{all} \end{pmatrix}
+ \begin{pmatrix} x_0 \\ y_0 \end{pmatrix}
```

유성기어에는 $y_0 = d_c/2$ 가 부여되어 캐리어 위에 배치된다.

#### (7-i) 사이클로이드 vs 인볼루트 — 핵심 차이 요약

| 항목 | 인볼루트 (GPG) | 사이클로이드 (CPG) |
|------|----------------|-------------------|
| 플랭크 곡선 | 기원 원의 전개선 | 굴림원의 궤적 (epi/hypo) |
| 압력각 | 상수 $\alpha_0$ (항상 일정) | 롤각에 따라 연속 변화 |
| 콩주(conjugacy) | 기원 원의 둘레에서 일정한 속도비 | 피치점에서만 정확히 접촉 |
| 백래시 적용 | 플랭크 회전 | 치두께 직접 조절 ($t_{half}$) |
| 전위 효과 | 치두께 변화 → 운용 압력각 $\alpha_w$ 로 흡수 | 단별 운용 모듈 $m_w$ 통일로 피치 일치 ($s_p = (\pi/2 - B) m_w$) |
| 루트 필렛 | 트로코이드 (호브 궤적) | 접선 원호 필렛 |

`design.py`에서는 사이클로이드 기어를 고유 색상(1단 `#95c4ed`, 2단 `#19609d`)으로 그린다.

### 3.8 예상 효율 및 역구동 가능 여부 판별 — `PGS._calc_efficiency()`

ISO/TR 14179-2 기반의 **손실 통합 모델(치면 슬라이딩·롤링 + 베어링 + 실 + 속도 연동 교반 손실)**과 **고정 캐리어(캐리어 좌표계 상대 동력 흐름) 효율 해석법**을 결합하여, Simple 및 3K-Wolfrom의 모든 조립 구성에 대해 **총 정구동 효율($\eta_F$)**, **총 역구동 효율($\eta_R$)**, **역구동 가능 여부(3단계 상세 판정 + 2단계 최종 결론)**를 산출한다. 치면 마찰은 **동적 미끄럼 $\mu_d$**(정상 운전) / **정지 미끄럼 $\mu_s$**(정지 이탈, $n_{s1}=0$ 에서 교반 손실 0) / **구름 $\mu_r$**(두 영역 공통)로 분리되어 동일 기하에서 두 영역의 효율을 각각 계산한다.

#### (1) 개별 치면 물림 손실 ($\psi_1, \psi_2, \psi_3$) + 구름 손실 ($\mu_r$) 과 치면 손실 계수 ($H_v$)

고정 캐리어 기준에서 각 물림쌍의 치면 슬라이딩 손실률 $\psi_i$ 는 정상 운전 시 동적 계수 $\mu_d$, 정지 이탈 시 정적 계수 $\mu_s$ 를 사용하며, 순수 치면 물림 효율에서는 구름 손실을 추가로 차감한다.

```math
\begin{aligned}
\psi_1 &= \mu \pi \left(\frac{1}{Z_{s1}} + \frac{1}{Z_{p1}}\right) H_{v1} && (\text{1단 외접: } \mathrm{Gs1}\text{--}\mathrm{Gp1}),\\[4pt]
\psi_2 &= \mu \pi \left(\frac{1}{Z_{p1}} - \frac{1}{|Z_{r1}|}\right) H_{v2} && (\text{1단 내접: } \mathrm{Gp1}\text{--}\mathrm{Gr1}),\\[4pt]
\psi_3 &= \mu \pi \left(\frac{1}{Z_{p2}} - \frac{1}{|Z_{r2}|}\right) H_{v3} && (\text{2단 내접: } \mathrm{Gp2}\text{--}\mathrm{Gr2, Wolfrom})
\end{aligned}
```

각 물림쌍의 운용 압력각 $\alpha_w$ 와 접근/후퇴 물림률($\varepsilon_1, \varepsilon_2$, 정면 물림률 $\varepsilon_\alpha = \varepsilon_1 + \varepsilon_2$)을 실제 치형 치수($Z, m, x, A, \alpha_0, d_c$ 및 §3.5의 자동 링 전위 $x_{r1}, x_{r2}$)로부터 계산한다. 작용선 위의 정규화 물림 구간 $[-\varepsilon_1,\, +\varepsilon_2]$ 에서 동시 물림 잇수 $N(s)$ 에 따른 하중 분담 $w(s) = 1/N(s)$ 를 적분하여 치면 손실 계수 $H_v$ 를 구한다.

```math
H_v = 2 \int_{-\varepsilon_1}^{\varepsilon_2} \frac{|s|}{N(s)}\,ds
```

- 표준 피치점 통과 물림($0 \le \varepsilon_1, \varepsilon_2 \le 1$, $1 \le \varepsilon_\alpha \le 2$)에서는 잘 알려진 Ohlendorf 공식 $H_v = 1 - \varepsilon_\alpha + \varepsilon_1^2 + \varepsilon_2^2$ 과 정확히 일치한다.
- Wolfrom 2단 내접처럼 링 전위가 커서 물림 구간이 피치점 한쪽으로 치우친 경우나 고물림률($\varepsilon_\alpha > 2$)에서도 구간 적분으로 정확히 계산된다.
- 기하 검사 미통과 등으로 물림률 산출이 불가능한 비정상 기하에서는 단순 Merritt 근사($H_v = 1.0$)로 안전 폴백하며 출력에 주석(`*fallback Hv=1.0`)을 남긴다.

**구름 손실과 합성 물림 효율.** 구름 마찰 손실은 슬라이딩과 **동일한 작용선 구간·동일한 하중 분담 $w(s) = 1/N(s)$** 으로 적분하여 무차원 구름 레버리지 계수 $k_{\text{roll}}$ 을 얻는다(가중 평균 접촉 좌표 $\bar{s} = \int w(s)\,s\,ds / \int w(s)\,ds$):

```math
k_{\text{roll}} = \tan\alpha_w + \pi\left(\frac{1}{Z_1} \mp \frac{1}{Z_2}\right)\bar{s},
\qquad
\eta_{\text{mesh},i} = \max\!\big(0,\; 1 - \mu_{\text{slide},i}\,k_{\text{slide},i} - \mu_r\,k_{\text{roll},i}\big)
```

- $k_{\text{slide},i} = \pi(1/Z_1 \mp 1/Z_2)\,H_{vi}$ 는 위에서 구한 Ohlendorf 슬라이딩 계수이다(외접 $-$ / 내접 $+$).
- 대칭 물림($\varepsilon_1 = \varepsilon_2$)에서는 $\bar{s} = 0$ 이 되어 $k_{\text{roll}} = \tan\alpha_w$ 로 정확히 환원된다.
- **두 영역, 하나의 기하**: 동적 영역은 정격 속도 $n_{s1}$ 에서 $\mu_{\text{slide}} = \mu_d$, 정지 이탈 영역은 $n_{s1} = 0$(교반 손실 0)에서 $\mu_{\text{slide}} = \mu_s$ 를 사용하며, $\mu_r$ 은 두 영역에 공통 적용된다. $\mu_r = 0$ & $\mu_s = \mu_d$ 로 두면 기존 순수 슬라이딩 모델과 완전히 동일해진다.
- 구름 손실은 캐리어 루프 내부에서 유성 핀 베어링 손실과 동일한 방식으로 차감되므로 자가잠금 임계 $\mu_{\text{lock}}$ 도 $\psi_{b,i}$ 와 같은 방향으로 이동한다: $\;\eta_i = \max(0,\; 1 - \mu_{\text{slide}}\,\psi'_i - \psi_{b,i} - \mu_r k_{\text{roll},i})$.


#### (2) 베어링(4개 위치 분리 · 기하 기반 계수 $k$) · 실 · 입력속도 연동 교반(Churning) 손실

1. **베어링 손실 (부하 의존, $\mu_{b,\text{in}}, \mu_{b,p}, \mu_{b,c}, \mu_{b,\text{out}}$)**
   - 베어링 마찰계수를 **Input Shaft / Planet Pin / Carrier / Output Shaft** 4개 그룹으로 독립 입력하며, 각 베어링의 유효 직경 $d_b$ 와 무차원 레버리지 계수 $k$ 는 기어 기하 치수로부터 자동 산출된다.
   - **유성 핀 베어링 (Planet Pin, $\mu_{b,p}$ — 캐리어 동력 순환 루프 내부)**: `model.csv`의 캐리어 핀 직경 규칙 $d_{\text{pin}} = \mathrm{clip}(d_{p,\min} - 10 m_{\min},\; 0.25\,d_{p,\min},\; 0.70\,d_{p,\min})$ 을 사용하여 각 물림의 핀 베어링 손실률을 구하고, 캐리어 좌표계 유효 물림 효율 $\eta_i$ 에서 직접 차감한다(순환 동력 배율 및 $\mu_{\text{lock}}$ 에 직접 반영).

```math
\psi_{b,1} = \psi_{b,2} = \frac{\mu_{b,p}}{\cos\alpha_0}\frac{d_{\text{pin}}}{d_{p1}}, \qquad
\psi_{b,3} = \frac{\mu_{b,p}}{\cos\alpha_0}\frac{d_{\text{pin}}}{d_{p2}}, \qquad
\eta_i = \max\!\big(0,\; 1 - \psi_i - \psi_{b,i}\big)
```

   - **외부 축·캐리어 지지 베어링 ($\mu_{b,\text{in}}, \mu_{b,c}, \mu_{b,\text{out}}$ — 캐리어 루프 외부 직렬)**:

| 베어링 그룹 | 유효 베어링 직경 $d_b$ [mm] | 기하 계수 $k$ | 효율 $\eta_b = \max(0,\, 1 - k\mu_b/\cos\alpha_0)$ |
|-------------|-----------------------------|---------------|-----------------------------------------------------|
| Input Shaft ($\mu_{b,\text{in}}$) | $d_{b,\text{in}} = \mathrm{clip}(d_{s1} - 6 m_1,\; 0.35\,d_{s1},\; 0.75\,d_{s1})$ | $k_{\text{in}} = d_{b,\text{in}} / d_{s1}$ | $\eta_{b,\text{in}}$ (모든 구성 활성) |
| Carrier ($\mu_{b,c}$) | $d_{b,c} = d_c$ | $k_c = \dfrac{d_c}{d_{s1} + d_{r1}} = \dfrac{d_c}{d_{s1}(1 + l_1)}$ | $\eta_{b,c}$ (**Wolfrom Type-3K 자유 회전 캐리어 전용**) |
| Output Shaft — Ring 출력 ($\mu_{b,\text{out}}$) | $d_{b,\text{out},r} = d_{r,\text{out}} + 4 m_{\text{out}}$ | $k_{\text{out},r} = d_{b,\text{out},r} / d_{r,\text{out}}$ | $\eta_{b,\text{out},r}$ (`Gr2` 또는 `Gr1` 출력 구성) |
| Output Shaft — Carrier 출력 ($\mu_{b,\text{out}}$) | $d_{b,\text{out},c} = \tfrac{1}{2}(d_{s1} + d_c)$ | $k_{\text{out},c} = d_{b,\text{out},c} / d_c$ | $\eta_{b,\text{out},c}$ (캐리어 출력 구성, **1회만 적용하여 이중 계상 방지**) |

   - **조립(Lockup) 구성별 외부 베어링 효율 $\eta_{b,\text{ext}}$** (Carrier Fixed에서는 캐리어 정지이므로 캐리어 베어링 손실 0, Carrier Output에서는 Output Shaft Bearing만 1회 적용):
     - Wolfrom **Type-3K** (Carrier Free, Ring2 Output): $\eta_{b,\text{ext,3K}} = \eta_{b,\text{in}}\,\eta_{b,c}\,\eta_{b,\text{out},r}$
     - Wolfrom **Ring2 Fixed, Carrier Output**: $\eta_{b,\text{ext,R2F}} = \eta_{b,\text{in}}\,\eta_{b,\text{out},c}$
     - Wolfrom **Carrier Fixed, Ring2 Output**: $\eta_{b,\text{ext,CF}} = \eta_{b,\text{in}}\,\eta_{b,\text{out},r}$
     - Simple **Carrier Fixed, Ring1 Output**: $\eta_{b,\text{ext,CF}} = \eta_{b,\text{in}}\,\eta_{b,\text{out},r}$
     - Simple **Ring1 Fixed, Carrier Output**: $\eta_{b,\text{ext,RF}} = \eta_{b,\text{in}}\,\eta_{b,\text{out},c}$

2. **실(Seal) 손실 (무부하 기생 손실, $\zeta_s$)**
   - 하우징 입·출력 축 실의 무부하 마찰 손실 비율 $\zeta_s$ 를 기생 손실로 차감한다.

3. **교반(Churning) 손실 (무부하·속도 의존 기생 손실, $k_c$, $n_{s1}$)**
   - 윤활유·그리스 교반 동력 손실은 회전수의 세제곱($P_{VZ0}\propto \omega^3$), 정격 전달 동력은 회전수에 비례($P_{\text{in}}\propto \omega$)하므로, 교반 손실 비율은 **입력 속도 $n_{s1}$ 의 제곱**에 비례한다(기준 속도 $n_{\text{ref}} = 1000\text{ [rpm]}$).

```math
\zeta_{\text{churn}}(n_{s1}) = k_c \left(\frac{|n_{s1}|}{1000}\right)^2, \qquad
\zeta_{\text{parasitic}} = \zeta_s + \zeta_{\text{churn}}(n_{s1})
```

참고용으로 입력 태양기어 피치선속도 $v_{t,s1} = \dfrac{\pi d_{s1} |n_{s1}|}{60000}$ [m/s] 도 함께 출력된다.

#### (3) 3K-Wolfrom 구성별 정구동($\eta_F$) · 역구동($\eta_R$) 효율

캐리어 좌표계에서 복합 유성기어(`Gp1`+`Gp2`)의 동력 평형과 전체 토크 평형($T_{s1} + T_{r1} + T_{r2} = 0$)을 연립하여 부하 의존 효율($\eta_{F,\text{load}}, \eta_{R,\text{load}}$)을 구한 뒤, ISO/TR 14179-2 방식에 따라 기생 손실($\zeta_{\text{parasitic}} = \zeta_s + \zeta_{\text{churn}}$)을 차감한다.

**A. Type-3K : Carrier Free, Ring1 Fixed, Ring2 Output (`g22`)** — 내부 순환 동력(recirculating power)이 존재하며, $l_2$ 가 $1$ 에 가까워질수록 효율이 급감하고 **자가잠금(Self-Locking)** 이 발생할 수 있다.

$l_2 < 1$ (입력·출력 동방향 회전):

```math
\boxed{
\begin{aligned}
\eta_{F,\text{core}} &= \frac{1 + \eta_1 \eta_2 l_1}{1 + l_1} \cdot \frac{1 - l_2}{1 - \eta_2 \eta_3 l_2},\\[6pt]
\eta_{R,\text{core}} &= \frac{\eta_1 (1 + l_1)}{\eta_3 (\eta_1 \eta_2 + l_1)} \cdot \frac{\eta_2 \eta_3 - l_2}{1 - l_2}
\end{aligned}
}
```

$l_2 > 1$ (입력·출력 역방향 회전):

```math
\boxed{
\begin{aligned}
\eta_{F,\text{core}} &= \frac{\eta_3 (\eta_2 + \eta_1 l_1)}{1 + l_1} \cdot \frac{l_2 - 1}{l_2 - \eta_2 \eta_3},\\[6pt]
\eta_{R,\text{core}} &= \frac{\eta_1 (1 + l_1)}{\eta_1 + \eta_2 l_1} \cdot \frac{\eta_2 \eta_3 l_2 - 1}{l_2 - 1}
\end{aligned}
}
```

외부 베어링($\eta_{b,\text{ext,3K}} = \eta_{b,\text{in}}\,\eta_{b,c}\,\eta_{b,\text{out},r}$)과 기생 손실(실·교반)을 포함한 총 효율:

```math
\begin{aligned}
\eta_{F,\text{load}} &= \eta_{b,\text{ext,3K}}\,\eta_{F,\text{core}}, &
\eta_F &= \max\!\big(0,\; \eta_{F,\text{load}} - \zeta_{\text{parasitic}}\big),\\[4pt]
\eta_{R,\text{load}} &= \eta_{b,\text{ext,3K}}\,\eta_{R,\text{core}}, &
\eta_R &= \eta_{R,\text{load}} - \zeta_{\text{parasitic}}
\end{aligned}
```

- **자가잠금 조건 (역구동 불가)**: 치면+유성 핀 베어링 순환 손실($\eta_2 \eta_3 \le \min(l_2,\, 1/l_2)$) 또는 외부 베어링·기생 손실까지 합산한 총 역구동 효율 $\eta_R \le 0$ 일 때 역구동 불가가 된다.
- **임계 자가잠금 마찰계수 ($\mu_{\text{lock}}$)**: 현재 입력된 4개 베어링·실·교반 손실 조건을 유지한 상태에서 $\eta_R(\mu) = 0$ 이 되는 치면 마찰계수 $\mu_{\text{lock}}$ 을 수치 해(이분법)로 산출하여 함께 출력한다.

**B. Ring2 Fixed, Carrier Output (`g1`)** — 링1이 유휴(무부하)이므로 Mesh 1과 Mesh 3만 거치는 2K-H 감속기($p_B = g_{r2p2}\,g_{p1s} = g_1 - 1$)와 동일하며, 캐리어가 출력축이므로 $\eta_{b,\text{ext,R2F}} = \eta_{b,\text{in}}\,\eta_{b,\text{out},c}$ 를 1회만 적용한다:

```math
\eta_{F,\text{load}} = \eta_{b,\text{ext,R2F}}\,\frac{1 + \eta_1 \eta_3 (g_1 - 1)}{g_1}, \qquad
\eta_{R,\text{load}} = \eta_{b,\text{ext,R2F}}\,\frac{\eta_1 \eta_3 g_1}{\eta_1 \eta_3 + (g_1 - 1)}
```

**C. Carrier Fixed, Ring2 Output (`g2`)** — 단순 직렬 2단 물림(순환 동력 없음, 캐리어 정지이므로 $\eta_{b,\text{ext,CF}} = \eta_{b,\text{in}}\,\eta_{b,\text{out},r}$):

```math
\eta_{F,\text{load}} = \eta_{R,\text{load}} = \eta_{b,\text{ext,CF}}\,\eta_1 \eta_3
```

(B·C 구성 역시 총 효율은 $\eta_{F,\text{load}} - \zeta_{\text{parasitic}}$, $\eta_{R,\text{load}} - \zeta_{\text{parasitic}}$ 로 계산된다.)

#### (4) Simple (2K-H) 구성별 효율 및 다단 직렬 효율

유효 물림 효율(치면 + 유성 핀 베어링) $\eta_0 = \eta_1 \eta_2$, 잇수비 $p = |Z_{r1}|/Z_{s1}$ 에 대해 단별 코어 효율($\eta_{\text{core}}$)과 외부 축 베어링 효율($\eta_{b,\text{ext}}$)은 다음과 같다:

- **Carrier Fixed, Ring1 Output (`g4`)**: $\eta_{F,\text{core}} = \eta_{R,\text{core}} = \eta_0$, $\eta_{b,\text{ext,CF}} = \eta_{b,\text{in}}\,\eta_{b,\text{out},r}$ (캐리어 정지 → 캐리어 베어링 손실 0)
- **Ring1 Fixed, Carrier Output (`g3 = 1 + p`)**: $\eta_{b,\text{ext,RF}} = \eta_{b,\text{in}}\,\eta_{b,\text{out},c}$ (Output 베어링만 1회 적용하여 이중 계상 방지)

```math
\eta_{F,\text{core}} = \frac{1 + p \eta_0}{1 + p}, \qquad
\eta_{R,\text{core}} = \frac{\eta_0 (1 + p)}{\eta_0 + p}
```

동일 단을 $k$ 단($k = 1, 2, 3$) 직렬 연결한 경우 단 내부 코어 효율만 단수만큼 거듭제곱($\eta_{\text{core}}^k$)되고, 하우징 양단 입·출력 축 베어링($\eta_{b,\text{ext}}$)과 실 손실($\zeta_s$)은 전체 감속기에 1회씩만 적용된다. 후단의 교반 손실은 단 감속비 $i$ 로 줄어든 회전수를 반영하여 $\zeta_{\text{churn}}^{(k)} = \sum_{j=0}^{k-1} \zeta_{\text{churn}}(n_{s1}/|i|^j)$ 로 합산된다:

```math
\eta_F^{(k)} = \max\!\big(0,\; \eta_{b,\text{ext}}\,\eta_{F,\text{core}}^k - \zeta_s - \zeta_{\text{churn}}^{(k)}\big), \qquad
\eta_R^{(k)} = \eta_{b,\text{ext}}\,\eta_{R,\text{core}}^k - \zeta_s - \zeta_{\text{churn}}^{(k)}
```

#### (5) 역구동 가능 여부 판별 체계 (3단계 상세 판정 + 2단계 최종 결론)

총 역구동 효율 $\eta_R$ 을 기준으로 **3단계 상세 판정(`Backdrivability Assessment (3-Tier)`)**과 **단순 2단계 최종 결론(`Backdrivable (Conclusion)`)**을 함께 출력한다.

| 역구동 효율 범위 | 3단계 상세 판정 | 2단계 최종 결론 | 공학적 해석 |
|------------------|-----------------|-----------------|-------------|
| $\eta_R \ge 20\%$ | `Good` | `Possible` | 여유 있게 원활한 역구동 가능 |
| $0\% < \eta_R < 20\%$ | `Marginal` | `Possible` | 이론상 역구동 가능하나 정지마찰·저항 변동에 민감하여 실제 역구동이 어려울 수 있음 |
| $\eta_R \le 0\%$ (또는 $l_2 = 1$) | `Self-Locking` | `Not Possible` | 치면·베어링·실·교반 손실 합산으로 역구동 불가 (보고서에는 $\eta_R = 0.00\%$ `(Self-Locking)` 표기) |

#### (6) 손실 프리셋 활용 팁

- 특정 손실 항목을 제외하고 순수 치면 효율만 확인하고 싶다면 `Loss Parameters` 카드에서 4개 베어링(`μb_in`, `μb_p`, `μb_c`, `μb_out`)과 `ζs`, `kc`를 `0.0 (None)`으로 선택하면 된다.
- 실제 로봇 감속기 설계 조합 예시: 플로팅 선기어·플로팅 캐리어는 `μb_in = 0.0`, `μb_c = 0.0 (Floating/None)`으로 두고, 유성 핀 부싱(`μb_p = 0.05`) 또는 크로스롤러 출력 베어링(`μb_out = 0.005 ~ 0.01`)을 독립 조합해 효율과 $\mu_{\text{lock}}$ 민감도를 바로 비교할 수 있다.
- 고속 운전(예: $n_{s1} \ge 3000$ rpm)에서는 교반 손실이 속도의 제곱으로 커지므로, `Oil splash`(`0.015`) 대신 `Oil mist`(`0.002`)나 `Grease`(`0.005`)로 전환했을 때의 효율 차이를 바로 비교할 수 있다.
- **Stick-Slip 위험 분리**: `μd` 는 실측값으로 두고 `μs` 를 `0.08 → 0.25` 로 올려 본다. 동적 판정은 `Good` 인데 정지 이탈 판정이 `Marginal`/`Self-Locking` 으로 내려가면 보고서는 `breakaway_lock` 으로 분류한다 — 즉 "움직일 때는 역구동되지만 정지 상태에서 출발하지 못할 수 있는" 설계이다.
- **표면조도 영향**: `μr` 을 `0.0008 (Honed)` → `0.005 (Hobbed)` 로 바꾸면 같은 `μd` 에서 총 효율이 통상 1.5~2.0 %p 낮아진다(차트 4에서 현재 설계 기준으로 정량 확인 가능).
- 구버전 보고서와 동일한 결과가 필요하면 `μs = μd`, `μr = 0.0` 으로 두거나, `mu_s`/`mu_r`/`T_in` 항목이 없는 보고서를 불러온 뒤(정밀 기본값으로 초기화됨) 값을 직접 조정한다.

#### (7) 결과 리포트 블록과 민감도 차트 7종 — `PGS.lockup_comparison_*()`, `PGS.loss_breakdown_*()`, `sensitivity.py`

효율 모델은 `Result/README.md`(및 Result 패널)에 다음 세 블록으로 출력된다.

1. **`Efficiency & Backdrivability`** (기존 블록 확장) — 손실 입력, 동적/정적 메시 효율과 구름 손실, 베어링·기생 손실 요약, 구성별 정·역방향 효율, 3단계 판정, 그리고 **정지 이탈 영역의 동일 항목과 통합 위험 설명**.
2. **`Lockup 구성별 효율 및 역구동성 비교 (동적 운전 vs. 정지 이탈)`** — 구성별 1행 표(감속비, 두 영역의 $\eta_F$/$\eta_R$, 판정 코드, 두 영역의 $\mu_{\text{lock}}$) + 구성별 상세 불릿 + **정지 이탈 위험 등급**:

| 위험 코드 | 의미 | 설계 대응 |
|-----------|------|-----------|
| `good` | 동적 운전·정지 이탈 모두 역구동 원활 | 없음 |
| `breakaway_marginal` | 정지 이탈은 가능하나 여유 20% 미만 | Stick-Slip 민감 — $\mu_s$ 저감(조도·윤활) |
| `breakaway_lock` | 운전 중에는 역구동되나 정지 이탈에서 잠김 | 기동 보조(예압 해제) 또는 $\mu_s$ 저감 |
| `speed_drag_lock` | 고속 교반 손실로 운전 중 잠김, 정지 이탈은 가능 | $k_c$ 저감(오일 미스트) 또는 정격속도 하향 |
| `self_locking` | 두 영역 모두 잠김($\eta_R \le 0$) | 구속 구성·감속비 변경 또는 마찰 저감 |
| `singular` | $l_2 = 1$ (운동학적 비 무한대) | 치수 조합 변경 |

3. **`손실 상세 분해 (치면 미끄럼·구름 · 4그룹 베어링 · 기생 손실)`** — 3개 표: (a) 물림별 $\varepsilon_\alpha$, $H_v$, $k_{\text{slide}}$, $k_{\text{roll}}$, 동적/정적 미끄럼 손실, 구름 손실, 동적/정적 메시 효율, (b) 4그룹 베어링($\mu_b$, 유효 직경 $d_b$, 레버리지 $k$, 손실률, 적용 조건), (c) 기생 손실(실·교반·태양 피치 선속도)의 두 영역 비교.

**민감도 차트 7종** (`sensitivity.compute_all_sweeps()`, `PGS_Sens_00…06_*.png` + 동명 `*.csv` 로 저장되고 보고서에 임베드됨):

| # | 차트 파일 | 스윕 축 | 핵심 판독값 |
|---|-----------|---------|-------------|
| 1 | `PGS_Sens_00_NoLoad_BackdriveTorque_Time` | 시간 (무부하, $T_{\text{out,ref}} = 0.1$ Nm 고정 최소) | $\mu_s$ 기준 기동 토크 $T(0)$, $\mu_d$ 기준 정상상태 $T_{ss}$, 수렴 시간 |
| 2 | `PGS_Sens_01_StaticFriction_BreakawayTorque` | $\mu_s$ | 필요 정·역방향 정지 이탈 토크, $\mu_{\text{lock,stat}}$ 점근 |
| 3 | `PGS_Sens_02_DynamicFriction_Efficiency` | $\mu_d$ | $\eta_F$, $\eta_R$(동적), $\eta_R$(정적), $\mu_{\text{lock,dyn}}$ |
| 4 | `PGS_Sens_03_RollingFriction_Efficiency` | $\mu_r$ | 표면조도별(호닝→호빙) 효율 손실 |
| 5 | `PGS_Sens_04_Speed_Efficiency_Churning` | $n_{s1}$ | 속도 대비 효율 및 교반 손실 |
| 6 | `PGS_Sens_05_InputTorque_Efficiency` | $T_{\text{in}}$ | 정격 토크 $T_{\text{in,rated}}$ 부근 입력 토크 대비 효율(저부하 기생 손실 지배) |
| 7 | `PGS_Sens_06_OutputTorque_Efficiency` | $T_{\text{out}} = T_{\text{in}}|i|$ | $T_{\text{out,ref}}$ 부근 출력 토크 대비 효율 |

차트 1은 Stribeck 완화 $\mu(t) = \mu_d + (\mu_s - \mu_d)\exp\!\big(-(n(t)/n_{\text{str}})^2\big)$ ($n(t) = |n_{s1}|(1 - e^{-t/\tau_n})$, $n_{\text{str}} = 0.25|n_{s1}|$, $\tau_n = 30/|n_{s1}|$ s)를, 차트 6·7은 부하 의존 효율에서 기생 손실 $\zeta_{\text{parasitic}}$ 을 동력 항으로 차감하는 모델을 사용한다.

**자동 Autofit 및 이미지 캡쳐** (`sensitivity._fit_axes()` / `_autofit()` / `_save()`): 모든 차트는 **캡쳐 직전에 데이터에 맞춰 자동 Autofit** 된다 — 축 범위는 유한한 곡선 데이터와 표시 마커(현재 $\mu_d$/$\mu_s$/$\mu_r$/$n_{s1}$/$T_{\text{ref}}$, $\mu_{\text{lock}}$, $T(0)$, $T_{ss}$)를 포함해 일정 비율의 여백만 두고 산출하며, 우측 교반 손실축은 독립적으로 맞추고, 범례는 축 내부에 자동 배치한 뒤 `tight_layout()` 으로 정리한다. 이어서 **150 dpi + `bbox_inches="tight"`(+0.10 in 패딩)** 로 캡쳐하므로 제목·부제·눈금·범례·주석이 잘리지 않고 불필요한 여백도 남지 않는다. 의도적으로 상한을 두는 축은 2개뿐이다: 차트 2는 표시 대역(역방향 곡선이 $\mu_{\text{lock,stat}}$ 에서 발산)까지만, 효율 축은 100%까지만 표시한다.

### 3.9 운동학적 1피치 이끝 간섭 검증 및 유성기어 위상 정렬 — `interference.py` / `design.py`

#### (1) 유성기어 배열 시 자전 위상 정렬 (`design._planet_self_spin()`)

0번 유성기어($\phi_0 = 0$, $+y$ 축)는 `Gs1`·`Gr1`·`Gr2`와 정확히 맞물리도록 위상이 정렬되어 있다. 나머지 $i$번째 유성기어($\phi_i = 2\pi i / N_p$, $i = 1, \ldots, N_p - 1$)는 $Z_{s1}$이나 $|Z_r|$이 $N_p$의 배수가 아닌 비인수분해 조합에서 단순 공전만 시키면 치형 위상이 어긋나므로, 공전 배치 전에 자체 중심 $(0, d_c/2)$ 기준으로 다음 자전각을 먼저 적용한다:

```math
\beta_{p1,i} = +\frac{Z_{s1}}{Z_{p1}}\,\phi_i, \qquad
\beta_{p2,i} = -\frac{|Z_{r2}|}{Z_{p2}}\,\phi_i
```

1단 등간 배치 조건 $(Z_{s1} + |Z_{r1}|) \bmod N_p = 0$ 이 성립하면 $\beta_{p1,i} \equiv -(|Z_{r1}|/Z_{p1})\phi_i \pmod{2\pi/Z_{p1}}$ 이므로, 모든 1단 유성기어가 태양기어와 링1기어에 동시에 정확히 맞물린다.

#### (2) 1피치 양방향 회전 스윕 이끝 간섭 검사 (`interference.check_profile_interference()`)

**Involute(`GPG`)와 Cycloid(`CPG`) 치형 모두**에 대해, 실제 생성된 치형 폐곡선(플랭크 + 치끝 라운드 `E` + 루트 필렛 `C` + 백래시 `B` 포함)을 캐리어 고정 좌표계에서 **정확히 1피치 주기** 동안 36스텝 회전시키며 양방향 침투 깊이를 측정한다:

- **1단 외접 (`Gs1-Gp1`)**: $\theta_s \in [0,\, 2\pi/Z_{s1})$, $\;\theta_p = -(Z_{s1}/Z_{p1})\,\theta_s$ — `Gp1` 정점의 `Gs1` 내부 침범 및 `Gs1` 정점의 `Gp1` 내부 침범 양방향 검사
- **1단 내접 (`Gp1-Gr1`)**: $\theta_p \in [0,\, 2\pi/Z_{p1})$, $\;\theta_r = +(Z_{p1}/|Z_{r1}|)\,\theta_p$ — `Gp1` 정점의 `Gr1` 경계 외부 돌출 및 `Gr1` 내치 정점의 `Gp1` 내부 침범 양방향 검사
- **2단 내접 (`Gp2-Gr2`, Wolfrom)**: $\theta_{p2} \in [0,\, 2\pi/Z_{p2})$, $\;\theta_{r2} = +(Z_{p2}/|Z_{r2}|)\,\theta_{p2}$ — 동일 내접 양방향 검사
- **유성기어 상호 이끝 틈새 (`Planets Stage1` / `Planets Stage2`)**: 실제 치형 최대 반경 $r_{\text{outer},p}$ 를 사용해 $d_c \sin(\pi/N_p) - 2\,r_{\text{outer},p} > 0$ 여부 판정
- **판정 공차 및 해석적 주석**: 침범 정점에서 상대 치형 선분까지의 최단 거리(point-to-segment distance) 최대값이 다각형 현 오차 공차 $\text{tol} = \max(0.003\,m,\, 0.002)\text{ [mm]}$ 이하이면 `OK`, 초과하면 `Fail`(최대 침투 깊이 [mm] 및 최악 위상각 [deg] 포함)로 보고한다. 아울러 $A \ge D$(바닥 간섭) 및 사이클로이드 언더컷 한계($r_p < 2 r_{\text{roll}}$) 경고 주석도 함께 출력한다.

#### (3) 최악 위상 확대 시각화 (`Tip Check` / 자동 팝업)

- `Run` 또는 `Load` 시 `Fail`이 검출되면 메인 도면과 함께 **최악 위상 확대 간섭 검사 창**이 자동 팝업되며, 공차를 초과한 모든 간섭 지점이 **빨간 원(`o`)** 으로 표시된다.
- 하단의 **`Tip Check`** 버튼을 누르면 `OK` 상태에서도 현재 선택된 모든 프로파일(`Involute` / `Cycloid` / `All`)의 확대 검사 창을 즉시 열어 각 물림쌍의 밀착·틈새를 직접 확인할 수 있다.

### 3.10 DIN 3967 치두께 공차 → 백래시 계수 — `din3967.py` / `design.derive_stage_backlash()`

**Involute Gear Spec** 카드에서 백래시 계수 $B$ 입력을 없애고, **Tolerance, e1 / e2** 셀렉트박스로 DIN 3967 공차 등급(`g21`~`g28`)을 선택하면 각 단의 백래시 계수를 **치두께 공차 밴드의 중간값**에서 자동 산출한다.

```math
\begin{aligned}
&A_{sn,\text{mid}} = A_{sne} - \frac{T_{sn}}{2}
&&\Rightarrow\qquad
s_{\text{red,mid}} = \left|A_{sne}\right| + \frac{T_{sn}}{2}\ \ [\mu m]\\[4pt]
&B_{\text{stage}} = \frac{s_{\text{red,mid},1} + s_{\text{red,mid},2}}{2\cdot 1000\cdot m}\ \ [-]
\end{aligned}
```

- **표 조회** — DIN 3967은 기준직경 $d = z\,m$ 로 셀을 선택한다: Table 1은 허용차 계열(`g`)의 상편차 $A_{sne}$, Table 2는 등급(`21`~`28`)의 치두께 공차 $T_{sn}$. 한 기어의 공차 밴드는 $[A_{sne} - T_{sn},\, A_{sne}]$ 이므로 밴드 중간의 치두께 감소량은 $\left|A_{sne}\right| + T_{sn}/2$ 이다.
- **한 쌍으로 결합** — PGS는 한 단의 모든 기어 치두께를 $B\,m$ 만큼 얇게 하므로, 두 기어의 감소량 합이 이론 중간 백래시 $j = 2\,B\,m$ 이 된다. 따라서 산출식은 **두 기어 중간 감소량의 평균**을 모듈로 나눈 값이다.
- **단(stage) 대응** — 1단은 `e1` 을 태양/유성 기준직경($d_{s1}$, $d_{p1}$)에, 2단은 `e2` 를 유성/링 기준직경($d_{p2}$, $d_{r2}$)에 적용한다. Simple 타입에는 2단이 없으므로 `e2` 는 비활성화된다.
- **내부 적용** — 산출된 계수는 치형 생성 전에 해당 단 모든 기어의 `GPG.backlash_factor` / `CPG.backlash_factor` 에 기록되므로 **Plot, DXF/CSV 내보내기, `model.csv`, 보고서가 모두 산출된 백래시를 사용**한다. 보고서에는 등급, 단별 산출 계수, μm 중간 감소량이 표시된다.

```
* Tolerance Class, e1 = g26
* Backlash Factor, B1 (stage 1) = 0.0325 [derived from g26: d = 9.60/31.20 mm, s_red,mid = 20.0/32.0 um]
```

- **기준값 검증** — `g26`, $m = 0.8\,$mm, $d \approx 10$~$50\,$mm 이면 $B = 0.040$ 으로 기존 PGS 기본값과 일치한다(예제 설계의 12치 태양기어는 $d_{s1} = 9.6\,$mm 로 $d \le 10$ 행에 걸려 조금 작은 값이 산출된다).
- **`model.csv`** — `Gear Tooth Thickness Tolerance` 열이 고정값 `g26` 대신 선택한 단별 등급을 기록한다.
- **폴백** — 기준직경이 DIN 3967 범위를 벗어나거나 코드를 해석할 수 없으면 기존 값 $B = 0.04$ 를 사용하고 보고서에 `(fallback: table range exceeded)` 로 표기한다.
- **하위 호환** — 이전 보고서는 `Backlash Factor, B` 만 있고 `e1`/`e2` 가 없으므로 기본 `g26`/`g26` 으로 로드되어 계수를 다시 산출한다(고정 B 값은 더 이상 사용하지 않는다).



## 4. 플로우차트

> **레이아웃 노트**: 플로우차트는 세로 단일 체인으로 그리면 세로로 길고, 가로 단일 체인으로 그리면 가로로 길어진다.
> 여기서는 관련 단계들을 서브그래프 레인(열)으로 묶어 좌→우로 배열함으로써, 내보내기(export) 이미지가 정사각형에 가깝도록 구성했다.
> 단계 순서는 각 노드의 ①②③… 번호로 추적한다.

### 4.1 전체 프로그램 플로우 (`design.py` + `PGS.py` + `GPG.py`/`CPG.py` + `interference.py`)

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 25, "rankSpacing": 45, "padding": 8}}}%%
flowchart LR
    subgraph COL1["열Ⅰ. 준비 · 입력"]
        direction TB
        S1["① 프로그램 시작 · 초기화<br/>스크롤 GUI 빌드 · 기본값 · 초기 1회 계산"] --> S2(["② 입력 대기"])
        S2 -->|"Run / Tip Check"| S3["③ read_parameters<br/>GUI 입력(치수·손실 4종) → P1·gears 이관"]
    end

    subgraph COL2["열Ⅱ. 치수 · 효율 · 기하 검사"]
        direction TB
        S4{"④ Type ?"} -->|"Simple"| S5a["⑤ calc : 단순 레이아웃<br/>g3, g4 · 속도 · 4대 손실 효율/역구동"]
        S4 -->|"Wolfrom"| S5b["⑤ calc : 3K 치수 배치 해<br/>Zr1·Zr2 정수 확정 · Zp1·Zs2 도출<br/>g1, g2, g22 · 속도 · 4대 손실 효율/역구동"]
        S5a --> S6["⑥ output 출력<br/>checks_run · 6종 기하 검사"]
        S5b --> S6
    end

    subgraph COL3["열Ⅲ. 치형 생성 · 1피치 간섭 검사 · 출력"]
        direction TB
        S7["⑦ finalize_parameters<br/>GPG: 링 전위 xr 자동 산출<br/>CPG: 단별 운용 모듈 mw 통일"] --> S8{"⑧ 치형 프로파일"}
        S8 -->|"Involute"| S9a["⑨ GPG.calc ×6<br/>인볼루트 점군"]
        S8 -->|"Cycloid"| S9b["⑨ CPG.calc ×6<br/>사이클로이드 점군"]
        S8 -->|"All"| S9c["⑨ GPG.calc + CPG.calc<br/>두 프로파일 병행 생성"]
        S9a --> S9d["⑩ interference.check_profile_interference<br/>1피치 회전 스윕 이끝 간섭 · 유성 틈새 검사"]
        S9b --> S9d
        S9c --> S9d
        S9d --> S10["⑪ build_report → 프리뷰/Tip Check<br/>Run(result/) · Save(Result/) 하위<br/>README.md · model.csv · PNG(TipCheck_ 포함)<br/>+ 기어별 Involute·Cycloid 폴더"]
        S10 --> S11(["⑫ 도면 표시 (Fail 시 확대 간섭창 자동 팝업)<br/>Exit 시 종료"])
    end

    COL1 --> COL2
    COL2 --> COL3
    COL2 -.->|"검사 미달 →<br/>값 수정 후 재실행"| COL1
```

### 4.2 치수 배치·기어비 계산 코어 (`PGS.calc` / `_calc_stage2`)

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 25, "rankSpacing": 45, "padding": 8}}}%%
flowchart LR
    subgraph COL1["열Ⅰ. 치수 배치"]
        direction TB
        A["① calc 시작"] --> B["② 링 치수 직접 할당<br/>Zr1(두 Type) 반올림·정수 확정<br/>Wolfrom: Zr2도 함께 할당"]
        B --> C["③ 등거리 조건에서<br/>Zp1 = (|Zr1| − Zs1)/2<br/>피치직경 ds1, dp1, dr1"]
        C --> D["④ dc = ds1 + dp1 + 2·m1·(xs1 + xp1)"]
    end

    subgraph COL2["열Ⅱ. 기어비"]
        direction TB
        E{"⑤ Wolfrom ?"} -->|"No"| F["⑥ g3 = 1 − Zr1/Zs1<br/>g4 = −Zr1/Zs1<br/>다단 직렬 거듭제곱 표시"]
        E -->|"Yes"| G["⑦ dp2, dr2 피치직경<br/>ds2 = dc − dp2 → Zs2<br/>gr2p2 = dr2/dp2<br/>g1 = 1 + gr2p2·gp1s<br/>g2 = −gr2p2·gp1s<br/>l1, l2 → g22 = (1+l1)/(1−l2)<br/>(l2 &gt; 1 이면 부호 반전)"]
        F --> H(["⑧ 결과 반환"])
        G --> H
    end

    COL1 --> COL2
```

### 4.3 치형 1개 생성 흐름 (`GPG._build_one_tooth` → `calc`)

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 25, "rankSpacing": 45, "padding": 8}}}%%
flowchart LR
    subgraph COL1["열Ⅰ. 치형 프로파일"]
        direction TB
        A["① calc 시작"] --> B["② 내접 관례 적용<br/>teeth/x/B 부호 반전<br/>A↔D · C↔E 교환"]
        B --> C["③ _compute_params<br/>θ_is · θ_ie · α_is · α_e 등<br/>세그먼트 경계 계산"]
        C --> D["④ 치형 세그먼트 점군 생성<br/>외호弧 → 치끝 라운드 → 인볼루트<br/>→ 루트 필렛(트로코이드) → 루트 호弧"]
        D --> E["⑤ 세그먼트 역순 연결 → 반쪽 치형<br/>y축 미러링 → 완전 치형"]
    end

    subgraph COL2["열Ⅱ. 배열 · 기준원"]
        direction TB
        F["⑥ 정렬각 회전 정렬<br/>π/2 − π/Z"] --> G["⑦ 피치각 2π/Z 간격으로<br/>Z개 치 회전 복사"]
        G --> H["⑧ (x0,y0) 평행이동<br/>rotate_angle 회전<br/>피치·외경·루트 기준원 작도"]
        H --> I(["plot_x, plot_y 완성"])
    end

    COL1 --> COL2
```

---

## 5. 조합 사전 탐색 도구 — PRE-OPT_3K-WOLFROM.py

`design.py`로 개별 설계를 하기 전에, **3K-Wolfrom 파라미터 공간을 스캔하여 기하적으로 성립 가능한 조합을 1차로 걸러내는 사전 탐색(pre-optimization) 도구**이다. 검색 결과를 표로 나열하고, 원하는 조합 하나를 골라 `design.py`로 넘겨 상세 설계로 바로 이어갈 수 있다.

```bash
uv run PRE-OPT_3K-WOLFROM.py   # 또는 Windows: PRE-OPT_3K-WOLFROM.bat / Linux: ./PRE-OPT_3K-WOLFROM.sh
```

### 5.1 Search Space 입력

독립 입력 7개($N_p$, $m_1$, $m_2$, $Z_{s1}$, $Z_{r1}$, $Z_{p2}$, $Z_{r2}$)를 **Min/Max/Step** 단위로 범위 지정한다. UI 배치 순서는 `Np → m1 → m2 → Zs1 → Zr1 → Zp2 → Zr2` 이다. 정수 치수 변수는 Step 없이 1씩 증가하고, 모듈($m_1$, $m_2$)만 Step 입력을 가진다.

기본값:

| 항목 | 범위 (Step) |
|------|--------------|
| Module1, m1 | 0.8 – 0.9 (0.1) |
| Module2, m2 | 1.2 – 1.3 (0.1) |
| Planet number, Np | 3 – 4 |
| Ring2 Teeth, Zr2 | 50 – 58 |
| Planet2 Teeth, Zp2 | 18 – 24 |
| Ring1 Teeth, Zr1 | 85 – 95 |
| Sun1 Teeth, Zs1 | 12 – 18 |

### 5.2 버튼 동작

하단 버튼은 왼쪽부터 **Start → Save → PGS → Exit** 순서로 배치된다.

- **Start** — 검색을 수행하고 **테이블만 채운다.** 폴더 선택 없이 **어떤 파일도 저장하지 않는다.** 완료 시 조합 개수와 상태가 하단에 표시된다.
- **Save** — Start **바로 오른쪽**. 현재 테이블(마지막 검색 결과)을 폴더 선택 후 `Result.xlsx`로 저장한다. 검색 전이면 경고하고, Excel 행 한도(1,048,576)를 초과하면 저장하지 않고 경고한다.
- **PGS** — Save **바로 오른쪽**. 테이블에서 **정확히 1행**을 선택한 경우에만 활성화된다. 선택한 조합의 파라미터($TYPE=3K\text{-Wolfrom}$, $m_1$, $m_2$, $N_p$, $Z_{r2}$, $Z_{p2}$, $Z_{r1}$, $Z_{s1}$)를 임시 보고서로 내보내고 `design.py <보고서>`를 실행하여 **파라미터가 자동 입력된 상태로 상세 설계 창을 연다** (§2.6 Load 참조).
- **Exit** — 프로그램 종료.

### 5.3 결과 테이블

컬럼 순서:

```
Np, m1, m2, Zs1, Zp1, Zr1, Zp2, Zr2, Dr1, Dr2, Ratio
```

- $Z_{p1} = (|Z_{r1}| - Z_{s1})/2$ — 1단 등거리 조건에서 자동 결정되는 유성 치수
- $D_{r1} = m_1\,|Z_{r1}|$, $D_{r2} = m_2\,|Z_{r2}|$ — 두 링기어 피치원 직경
- $Ratio$ — Type-3K 전체 감속비 $g_{22}$ (§3.4-c)

탐색은 성능상 두 단계 전처리로 수행한다. 1단($N_p, Z_{r1}, Z_{s1}$) 조합 중 검사 1·3·5·7·9와 1단 실성립 치수·치형/물림 기하 검사(검사 11)를 통과한 후보를 모으고, 2단($N_p, Z_{r2}, Z_{p2}$) 조합 중 검사 2·6·8·10 및 최소 유성 치수·치형 조건을 통과한 표를 조인한다. 조인 단계에서는 모듈에 의존하는 Non-Overlap 2(검사 4), 특이 감속비($l_2 = 1$) 제외, 그리고 공유 캐리어 직경 $d_c$ 기준 2단 피치원-잇수 정합($\alpha'_2 \in [10^\circ, 30^\circ]$)·물림률($\varepsilon_\alpha \ge 1.1$)·이끝-이뿌리 틈새·비꼬임 인볼루트 치형 검사(검사 12)를 판정한다. 결과 [Feasible Combinations] 표의 `Dr1`, `Dr2`, `Ratio`는 `PGS.py`의 기하 결과와 정확히 일치한다.

---

## 부록 A. 입력·출력 예시 (기본값: Wolfrom Zr1=90, Zr2=54)

입력: `TYPE=3K-Wolfrom, m1=0.8, m2=1.2, Np=3, Zr1=90, Zr2=54, Zp2=20, Zs1=12, ns1=1000[rpm], Gs1.X=Gp1.X=Gp2.X=0.4, B=0.04, α=20°, μ=0.08 (Grease), μb_in=μb_p=μb_c=0.002 (Ball/Needle), μb_out=0.005 (Crossed Roller), ζs=0.0 (None), kc=0.005 (Grease)`

주요 결과 (`Result/README.md`):

| 항목 | 값 |
|------|-----|
| Ratio (Sun–Planet1) | 3.25 |
| Ratio Total (Ring2 고정, 캐리어 출력) | 9.775 |
| Ratio Total (캐리어 고정, Ring2 출력) | −8.775 |
| **Ratio Total (Type-3K, Ring1 고정/Ring2 출력)** | **58.5 = 117/2** |
| Speed A (Type-3K): Gs1 / Carrier / Gr1 / Planet / Gr2 | +1000 / +117.647 / +0 / -153.846 / +17.094 [rpm] |
| Speed B (Ring2 고정): Gs1 / Carrier / Gr1 / Planet / Gr2 | +1000 / +102.302 / -17.391 / -173.913 / +0 [rpm] |
| Speed C (캐리어 고정): Gs1 / Carrier / Gr1 / Planet / Gr2 | +1000 / +0 / -133.333 / -307.692 / -113.96 [rpm] |
| Mesh Efficiency (Gs1–Gp1 / Gp1–Gr1 / Gp2–Gr2) | 98.42% / 99.73% / 99.50% (Contact Ratio = 1.36 / 1.59 / 1.52) |
| Bearing / Parasitic Losses (`ns1=1000 rpm`, `vt_s1=0.50 m/s`) | Input 0.11% (`k=0.50`) · Pin(M1/M2/M3) 0.08%/0.08%/0.11% · Carrier(3K) 0.11% (`k=0.52`) · Output Ring2 0.57% (`k=1.07`) / Carrier-Out 0.33% (`k=0.61`) · Seal 0.00%, Churning 0.50% |
| **Efficiency A (Type-3K): 정구동 / 역구동** | **91.74% / 91.39%** (`Good`, `mu_lock = 1.5247` → **`Possible`**) |
| Efficiency B (Ring2 고정): 정구동 / 역구동 | 97.05% / 97.04% (`Good` → `Possible`) |
| Efficiency C (캐리어 고정): 정구동 / 역구동 | 96.58% / 96.58% (`Good` → `Possible`) |
| Zs1 / Zp1 / Zr1 | 12 / 39 / −90 |
| Zs2 / Zp2 / Zr2 | 15.0667 / 20 / −54 |
| 캐리어 반경 | 21.04 mm |
| 6종 기하 검사 (1단) | Equal Distance OK, 간섭류 전부 OK |
| 운동학적 1피치 이끝 간섭 (`Involute`) | `Gs1-Gp1` / `Gp1-Gr1` / `Gp2-Gr2` 전부 `OK` (`pen = 0.0000 mm`), 유성 틈새 `+3.00 / +9.08 mm` |

---

Simple 예시 (수동 입력: `Zr1=36, Zs1=12, ns1=1000[rpm], Gs1.X=Gp1.X=0.4, B=0.04, α=20°, μ=0.08, μb_in=μb_p=0.002, μb_out=0.005, ζs=0.0, kc=0.005`):

입력: `TYPE=Simple, m1=0.5, Np=3, Zr1=36, Zs1=12, ns1=1000, mu=0.08, mu_b_in=mu_b_p=0.002, mu_b_out=0.005, zeta_s=0.0, kc=0.005`

| 항목 | 값 |
|------|-----|
| Zp1 / Zr1 | 12 / −36 |
| Ratio (Sun–Planet1) | 1.0 |
| Ratio Total (Carrier Output) `g3` | 4.0 |
| Ratio Total (Ring1 Output) `g4` | −3.0 |
| Speed ① (Carrier Fixed, Ring1 Output): Gs1 / Carrier / Gr1 / Gp1 | +1000 / +0 / −333.333 / −1000 [rpm] |
| Speed ② (Ring1 Fixed, Carrier Output): Gs1 / Carrier / Gr1 / Gp1 | +1000 / +250 / +0 / −500 [rpm] |
| Mesh Efficiency (Gs1–Gp1 / Gp1–Gr1) | 97.83% / 99.26% (Contact Ratio = 1.20 / 1.25) |
| Bearing / Parasitic Losses (`ns1=1000 rpm`, `vt_s1=0.31 m/s`) | Input 0.11% (`k=0.50`) · Pin(M1/M2) 0.05%/0.05% · Output Ring1 0.59% (`k=1.11`) / Carrier-Out 0.39% (`k=0.73`) · Seal 0.00%, Churning 0.50% |
| Efficiency ① (Carrier Fixed): 정구동 / 역구동 (1·2·3단) | 95.82% / 92.86% / 90.05% (`Good` → `Possible`) |
| Efficiency ② (Ring1 Fixed): 정구동 / 역구동 (1·2·3단) | 96.76% / 94.53% / 92.39% · 역 96.74% / 94.50% / 92.34% (`Good` → `Possible`) |

> 저장되는 결과 파일은 위 Wolfrom 예시와 마찬가지로 `Result/README.md`, `Involute_*/Cycloid_*/All_*` PNG(Simple은 12개), `Result/Gs1|Gp1|Gr1/` 기어 폴더 구조를 갖는다.
>
> CLI로 동일한 계산·저장을 재실행하려면 `uv run PGS_CLI.py Result/README.md SaveAll` (§2.9) 로 실행하면 된다.

## 부록 B. 제한 사항 및 주의

- 배치 방정식의 분모 조건: $m_1 \ne 0$ (압력각·모듈은 항상 양수이므로 실제 제약 없음). 2단 내접 물림이 성립하려면 $|Z_{r2}| > Z_{p2}$ 여야 한다.
- 간섭 검사류는 압력각 20°(표준)에서만 유효하다.
- 두 링 치수 $Z_{r1}$, $Z_{r2}$ 는 반올림되어 정수로 확정되며, 반올림 잔여 및 전위된 캐리어 반경과의 불일치는 링 전위로 흡수된다.
- $Z_{s2}$ 는 비정수가 될 수 있으며, 이는 모델상의 기하 참조값이다.
- **사이클로이드(`CPG`)는 비정수 치수 기어를 생성할 수 없다.** Wolfrom에서는 2단 태양기어 $Z_{s2}$ 가 비정수(예: 15.0667)로 나올 수 있다.
  - **Save(저장)** 경로: 사이클로이드 점군 생성에 실패하면(`창성원이 너무 큽니다 (rp > r 여야 합니다)` 등) 콘솔에 `WARN: cycloid profile generation failed (...)`
    로그를 남기고 **해당 Cycloid/All 도면만 건너뛴다.** 인볼루트 도면·보고서·기어별 CSV/DXF/FGPG2 결과는 모두 정상 저장되며, 기어별 `Involute/`, `Cycloid/` 폴더의 FGPG2 산출물은 실패와 무관하게 두 프로파일 모두 생성된다.
  - **Run(프리뷰)** 경로: `Cycloid Teeth` 또는 `All`을 선택한 상태에서 CPG 점군 생성 단계의 오류는 예외로 이어져 콘솔에 출력된다. 이때는 `Involute Teeth`를 쓰거나, $Z_{s1}$, $N_p$, $Z_{r2}$ 등을 바꿔 $Z_{s2}$ 가 정수가 되도록 조정해야 한다.
- 기하 검사 6종(§3.6)과 효율·역구동 판별(§3.8)은 인볼루트 치면 기하에 기반하므로, 사이클로이드 치형을 선택한 경우에는 참고용 추정치로 활용한다.
- 효율 계산은 치면 물림($\mu$), 4개 위치 분리 베어링($\mu_{b,\text{in}}, \mu_{b,p}, \mu_{b,c}, \mu_{b,\text{out}}$), 실($\zeta_s$), 입력속도 $n_{s1}$ 연동 교반($k_c$)의 4대 손실을 정격 부하 비율 기반으로 추정한다. 부분 부하(경부하)에서는 무부하 기생 손실(실·교반)의 상대 비중이 커질 수 있으며, 역구동 판정이 `Marginal`($0\% < \eta_R < 20\%$)인 조합은 여유 마찰계수($\mu_{\text{lock}}$)와 실물 시험을 함께 검토해야 한다.
- 기어비는 소수 6자리로 반올림되어 출력된다.
