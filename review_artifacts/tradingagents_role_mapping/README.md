# TradingAgents 역할 대응표 — 독립 검증 패키지

이 디렉터리는 `kis_trading_bot_unified`의 TradingAgents-inspired deterministic local-CSV 파이프라인을 독립 검토하기 위한 **읽기 전용 source snapshot**입니다.

## Provenance

- Source repository: `nicedugy/kis_trading_bot_unified`
- Source commit: `11b2a7207bcd4e27862b069535c94b6828eb0267`
- Source commit date: `2026-07-16T13:21:27+09:00`
- Snapshot scope: 역할 대응표, canonical daily wiring, typed schema, 직접 참여 agent 모듈 및 관련 계약 테스트
- 제외: CSV 데이터, 비밀값, 브로커/주문 자격증명, 로컬 실행 산출물

## 검토 대상

1. `source_snapshot/docs/TRADINGAGENTS_ROLE_MAPPING.md`
2. `source_snapshot/agents/local_trading_agents/run_daily_agent.py`
3. `source_snapshot/agents/local_trading_agents/schemas.py`
4. `source_snapshot/agents/local_trading_agents/`의 canonical-path 모듈
5. `source_snapshot/tests/`의 pipeline / research-debate / risk-debate / analysis-contract 테스트

## 검토 요청

아래를 **실제 코드 기준**으로 검증해 주세요.

1. Upstream `TauricResearch/TradingAgents` 역할 정의와 대응표의 정합성
2. 문서의 canonical 흐름이 `run_daily_agent.py`의 실제 wiring 및 `schemas.py` handoff 계약과 일치하는지
3. Market Analyst / Screener의 로컬 확장, News·Social·Fundamental의 관측용 비의사결정 경계, 그리고 주문·브로커 호출 부재가 코드에서 보장되는지

## 보고 형식

- 심각도: Blocker / Major / Minor / Note
- 근거: 파일 경로와 행 범위
- 판단: 확인됨 / 불일치 / 확인 불가
- 수정안: 최소 변경 제안
- 추정은 추정으로 표기하고, snapshot 범위 밖의 사항은 확인 불가로 명시

## 재현 검사(원본 저장소에서 수행됨)

```bash
python -m pytest \
  tests/test_local_trading_agents_pipeline.py \
  tests/test_local_trading_agents_research_debate.py \
  tests/test_local_trading_agents_risk_debate.py \
  tests/test_local_trading_agents_analysis_contract.py -q
```

원본 작업 당시 결과: `11 passed`.
