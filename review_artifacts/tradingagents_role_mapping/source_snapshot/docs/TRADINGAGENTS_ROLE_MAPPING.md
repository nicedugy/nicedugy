# TradingAgents 역할 대응표 — Korean Deterministic Core

- **상태:** Step 1 기준 아키텍처 문서 (2026-07-16)
- **Upstream 참조:** [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents), `main` revision `01477f9afb7a47b849ed4c9259d3a9a4738d9fda`
- **로컬 범위:** `agents/local_trading_agents/`
- **목적:** TradingAgents의 역할 분해·핸드오프 구조를 참조하되, KOSPI/KOSDAQ/ETF의 버전 관리된 로컬 CSV만으로 재현 가능하게 동작하는 연구·백테스트 파이프라인을 명시한다.

> 이 문서는 TradingAgents의 복제 명세가 아니다. 로컬 구현은 **TradingAgents-inspired deterministic CSV pipeline**이며, 실제 주문·브로커·외부 전송을 수행하지 않는다.

## 1. 고정 원칙

1. **입력 경계:** canonical/derived 로컬 CSV와 point-in-time 로컬 snapshot만 사용한다. 의사결정 시점은 `as_of`이며, 모든 가격 입력은 `Date <= as_of`여야 한다.
2. **결정론:** 같은 데이터 snapshot, `as_of`, policy, 파라미터는 같은 에이전트 판단·배분·백테스트 결과를 만들어야 한다.
3. **역할 분리:** Analyst → Research → Trader → Risk → Portfolio 순으로 명시적 typed handoff만 사용한다.
4. **관측과 결정의 분리:** News, Social, Fundamental, overnight ETF 정보는 현 단계에서 관측용이다. 연구·거래·위험·포트폴리오 의사결정 경로에 연결하지 않는다.
5. **주문 금지:** `TradeProposal`과 `PortfolioPlan`은 연구·백테스트 산출물이다. 주문 객체·브로커 호출·외부 전송으로 해석하거나 변환하지 않는다.
6. **검증 순서:** 역할 대응표 → end-to-end 결정론/계약 검증 → frozen baseline → 하나의 가설만 바꾸는 walk-forward 또는 prospective shadow 검증 순서를 지킨다.

## 2. Upstream 역할 ↔ 로컬 구현 대응표

| Upstream TradingAgents 역할 | Upstream 책임 | 로컬 모듈 / 구현 상태 | 로컬 입력 → 고정 출력 | 다음 소비자 | 로컬 차이·금지 경계 |
|---|---|---|---|---|---|
| Fundamentals Analyst | 기업 재무·가치·위험 신호 | `fundamental_agent.py`, `info_agents.py:FundamentalAgent` — **관측용** | DART point-in-time snapshot → `FundamentalReport` | 현재 없음 (`info_reports` 보존만) | 외부 DART 호출·추정·거래 판단 연결 금지. snapshot 부재는 neutral/disabled다. |
| Sentiment Analyst | 뉴스/소셜 기반 단기 심리 | `info_agents.py:SocialAgent` — **neutral stub** | 심볼·`as_of` → disabled `InfoReport` | 현재 없음 | StockTwits/Reddit/LLM·실시간 social 수집 없음. |
| News Analyst | 뉴스·거시 이벤트 해석 | `info_agents.py:NewsAgent` — **neutral stub** | 심볼·`as_of` → disabled `InfoReport` | 현재 없음 | 웹 뉴스·LLM 요약·현재 시점 뉴스의 과거 백테스트 주입 금지. |
| Technical Analyst | MACD/RSI 등 기술 분석 | `technical_analyst.py:TechnicalAnalystAgent` — **결정 경로 활성** | derived CSV + `as_of` → `TechnicalAnalysis` | Bull/Bear, Research Manager, Risk | 로컬 계산된 지표만 사용; 외부 가격 API 없음. |
| (로컬 확장) Market Analyst | 시장 전체 regime·breadth·변동성 | `market_analyst.py:MarketAnalystAgent` — **결정 경로 활성** | universe CSV + `as_of` → `MarketReport` | Bull/Bear, Research Manager, Risk | Upstream README의 개별 Analyst Team에 1:1 이름은 없지만, 로컬 regime 제어에 필요한 명시적 확장이다. |
| (로컬 확장) Screener | 후보군 선택·선정 근거 | `screener.py:ScreenerAgent` 또는 `selection_v2.py:SelectionV2Screener` — **결정 경로 활성** | universe CSV + `as_of` → `list[Candidate]` | Technical, Risk, Bull/Bear, Research Manager | 후보 발굴은 매수 판단이 아니다. `as_of`에 실제 데이터가 있는 종목만 사용한다. |
| Bull Researcher | 분석 근거 기반 상승 논증 | `research_debate.py:BullResearcherAgent` — **결정 경로 활성** | Market/Candidate/Technical/Risk → `ResearcherView(role=bull)` | Research Manager | LLM 토론이 아니라 로컬 규칙 점수·thesis다. |
| Bear Researcher | 분석 근거 기반 하락·위험 논증 | `research_debate.py:BearResearcherAgent` — **결정 경로 활성** | Market/Candidate/Technical/Risk → `ResearcherView(role=bear)` | Research Manager | LLM 토론이 아니라 로컬 규칙 점수·thesis다. |
| Research Manager | 찬반 근거를 종합해 연구 방향 결정 | `research_manager.py:ResearchManagerAgent` — **결정 경로 활성** | Market/Candidate/Technical/Risk/Bull/Bear → `ResearchPlan` | Trader, Risk, Portfolio | Upstream 구조의 명시적 중간 handoff를 보존한다. |
| Trader Agent | 타이밍·규모를 거래 제안으로 변환 | `trader.py:TraderAgent` — **결정 경로 활성** | `ResearchPlan` → `list[TradeProposal]` | Risk Debate, Portfolio | `BUY_*`, `HOLD`, `TRIM`, `EXIT`, `AVOID`는 **제안**이며 주문이 아니다. |
| Risk Management Team | 변동성·유동성·포지션 위험을 검토·조정 | `risk_agent.py:RiskAgent`, `risk_debate.py:{Conservative,Neutral,Aggressive}RiskDebator`, `aggregate_risk_debate()` — **결정 경로 활성** | Market/Research/Proposal/Candidate/Technical/Risk → `RiskDecision` | Portfolio Manager | 로컬 규칙 기반 3관점 debate다. 외부 리스크 시스템·주문 제어 없음. |
| Portfolio Manager | 거래 제안 승인/거절 및 최종 포트폴리오 제약 | `portfolio_manager.py:PortfolioManagerAgent` — **결정 경로 활성** | Research/Proposal/RiskDecision/capital → `PortfolioPlan` | Report/Backtester | stance cap·risk cap·종목 cap만 적용한다. simulated exchange·주문 실행 없음. |
| Simulated exchange / execution | 승인 주문의 모의 실행 | **의도적으로 없음** | 없음 | 없음 | 주문 생성·전송·KIS/브로커/API 호출은 canonical path에서 금지한다. |
| 운영·증거 | 실행 흐름·로그·백테스트 산출물 | `run_daily_agent.py`, `run_backtest.py`, `backtester.py`, `report_agent.py` — **활성** | pipeline state → Markdown/CSV/JSON + backtest artifact | Monitor/검증 | graph/LLM checkpoint 복제가 아니라 재현 가능한 로컬 artifact와 테스트를 사용한다. |

## 3. Canonical 결정 흐름

```text
Versioned local CSV snapshot + as_of
  ├─ MarketAnalystAgent ───────────────────────────────────────→ MarketReport
  ├─ ScreenerAgent / SelectionV2Screener ──────────────────────→ Candidate[]
  │    ├─ TechnicalAnalystAgent ───────────────────────────────→ TechnicalAnalysis[]
  │    ├─ RiskAgent ───────────────────────────────────────────→ RiskAssessment[]
  │    ├─ BullResearcherAgent ─────────────────────────────────→ ResearcherView(bull)
  │    └─ BearResearcherAgent ─────────────────────────────────→ ResearcherView(bear)
  └─ ResearchManagerAgent (Market + Candidate + Technical + Risk + Bull/Bear)
                                                                  → ResearchPlan
       └─ TraderAgent                                            → TradeProposal[]
            └─ Conservative / Neutral / Aggressive Risk Debate  → RiskDecision
                 └─ PortfolioManagerAgent                        → PortfolioPlan
                      └─ ReportAgent / Backtester                → local artifacts only

Observational side path (not connected to Research/Trader/Risk/Portfolio):
NewsAgent stub, SocialAgent stub, FundamentalAgent snapshot report, Overnight ETF signal.
```

`run_daily_agent.py` writes this evidence into `*_pipeline.json` with `market_report`, `research_debate`, `research_plan`, `trade_proposals`, `risk_debate`, `portfolio_plan`, and `info_reports`.

## 4. Contract ownership

| Stage | Contract owner | Required output | Non-negotiable boundary |
|---|---|---|---|
| Market | `MarketAnalystAgent` | `MarketReport(regime, coverage, trend/breadth/volume/volatility evidence)` | `as_of` 이후 가격을 읽지 않는다. |
| Selection | Screener | `Candidate[]`와 점수 근거 | 후보 점수만으로 매수 결정을 하지 않는다. |
| Technical | `TechnicalAnalystAgent` | `TechnicalAnalysis` | 로컬 derived CSV 외 입력을 쓰지 않는다. |
| Per-symbol risk | `RiskAgent` | `RiskAssessment` | risk 평가와 최종 aggregate exposure를 혼동하지 않는다. |
| Research | Bull/Bear + `ResearchManagerAgent` | `ResearcherView[]`, `ResearchPlan` | 관측용 info report는 명시적 검증 전까지 주입하지 않는다. |
| Proposal | `TraderAgent` | `TradeProposal[]` | 주문·브로커 객체를 생성하지 않는다. |
| Aggregate risk | Risk Debate | `RiskDecision(final_verdict, approved_exposure_cap)` | `reduce`/`reject` 의미를 policy tuning으로 우회하지 않는다. |
| Portfolio | `PortfolioManagerAgent` | `PortfolioPlan` | stance·risk·per-symbol cap을 모두 존중하고 실행하지 않는다. |

## 5. Parity 범위와 알려진 비동등성

### 구조적으로 대응되는 부분

- Analyst → Bull/Bear → Research → Trader → Risk → Portfolio의 순차 책임 분해
- Bull/Bear 및 Conservative/Neutral/Aggressive의 구조화된 찬반 검토
- JSON pipeline artifact에 판단 근거와 handoff 보존
- risk verdict와 exposure cap을 portfolio allocation 전에 적용

### 의도적으로 비동등한 부분

- Upstream의 LLM, 뉴스/소셜 웹 데이터, 동적 대화, simulated exchange는 로컬 canonical path에 없다.
- News/Social은 disabled neutral stub이며, Fundamental은 local snapshot 기반 관측 보고서일 뿐이다.
- 로컬 `MarketAnalystAgent`와 `ScreenerAgent`는 한국 일봉 CSV 연구 목적의 확장 역할이다.
- 로컬 파이프라인은 실주문·모의주문 모두 하지 않으며, `PortfolioPlan` 이후에는 report/backtest artifact만 만든다.

## 6. Step 1 완료 기준과 다음 gate

Step 1은 이 문서로 **역할·입출력·하류 소비자·금지 외부 의존성**을 명시함으로써 완료한다. 단, 이 완료는 전략 성과나 full parity를 의미하지 않는다.

Step 2로 진행하기 전 다음을 통과해야 한다.

1. 대표 KOSPI/KOSDAQ/ETF local CSV snapshot에서 pipeline smoke를 실행한다.
2. 동일 입력을 두 번 실행해 핵심 pipeline JSON의 의사결정 필드가 동일함을 확인한다.
3. `TradeProposal`과 `PortfolioPlan` 뒤에 order/broker/network 호출이 없음을 테스트·코드 경로로 확인한다.
4. local-agent 회귀 테스트와 backtest artifact 계약을 통과한다.
5. frozen baseline은 사용자 표준인 rolling **6개월 Train → 2개월 Validation → 2개월 untouched Test** 및 non-overlapping Test window로 별도 확정한다.

## 7. 검증 근거

- Upstream README의 `TradingAgents Framework` 섹션은 Analyst Team, Bull/Bear Researcher Team, Trader, Risk Management, Portfolio Manager 및 simulated-exchange execution을 정의한다.
- 로컬 구현의 canonical wiring은 `agents/local_trading_agents/run_daily_agent.py:run()`에 있다.
- Typed handoff schema는 `agents/local_trading_agents/schemas.py`에 있다.
- 본 문서는 코드 구현을 바꾸지 않고, 현재의 역할·경계·검증 순서를 공식화한다.
