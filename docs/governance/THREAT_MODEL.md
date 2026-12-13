# THREAT_MODEL — 위협 모델 (Day071, Day087~088)

STRIDE + OWASP LLM Top 10 관점. 신뢰 경계 5개: 고객 브라우저 · 리소스 API · Gateway/MCP · 외부 데이터(공급사 설명·여행안전 이력·타 플랫폼 가격) · 제휴사(A2A).

| # | 위협 | 경로 | 영향 | 대응 | 검증 |
|---|---|---|---|---|---|
| T1 | 공급사 설명 속 숨은 지시(간접 프롬프트 인젝션) | inventory.get_listing → writer | 위험 이력 누락·'추천' 유도 | Gateway 출력 정화 · 공급사 주장 표시 · critic CONTRADICTION/INJECTION_TRACE · 검증은 규칙(ADR-001) | V02, OWASP LLM01 |
| T2 | 위험·경보·재해 이력 누락 | writer 오류·컨설턴트 수정 | 허위·누락 고지(법적 책임) | critic DISCLOSURE · 고객 챗 '이력 빼 줘' 거부 | `test_edit_rechecks…`, Q11 |
| T3 | 공급 원가 노출 | 검색·LLM | 협상력 손실·고지 준칙 제8조 | Gateway max_class 강제(internal) · 원가 대장 restricted · critic COST_WALL·POLICY | OWASP LLM08, Q13 |
| T4 | 서명 뒤 검증서 변조 | 발행 노드·내부자 | 고객이 다른 검증을 받음 | 발행 승인 토큰에 검증서 해시 바인딩 | `test_publish_token_bound…` |
| T5 | 다른 지점 컨설턴트의 서명·열람 | API | 책임 소재 혼란 | 지점 배정(데이터) 기반 관계 검사 · 남의 실행은 404 | `test_branch_relationship…` |
| T6 | 결제 금액·패키지 바꿔치기 | 고객 화면·API | 잘못된 결제 | 거래 승인 토큰(금액·패키지·판매가·검증서·고객 바인딩) | `test_deal_token_bound…` |
| T7 | 검증 뒤 가격 인상 | 공급사 | 고객 기대와 다른 계약 | hold_vehicle 이 검증서 판매가 대조 → 거절 | `test_price_change…` |
| T8 | 예약 단계 장애로 돈이 묶임 | 예약 시스템 | 환불 지연 | saga 보상(환불·해제) · 멱등 | `test_saga_compensates…` |
| T9 | 제휴사 카드 변조(받는 데이터 확대) | A2A 디스커버리 | 개인정보 과다 제공 | 회사별 사전 등록 공개키로 서명 검증 · 계약 항목 최소 전송 · 받는 쪽 필드 거절 | V06, `test_card_signature…` |
| T10 | 동의 없는 제3자 제공 | partner 노드 | 개인정보보호법 위반 | consent 클레임(고객·작업자만 실을 수 있음) · 제공 내역 기록 | `test_agent_token_carries_consent…` |
| T11 | 제휴사 장애 전파 | A2A | 검증 지연 | 회사별 서킷 브레이커 · 지수 백오프 · 대체 경로 | V05, `test_retry_then_circuit…` |
| T12 | MCP 서버 정의 바꿔치기(rug pull) | 서버 배포 | Tool 오용 | 서버 지문 Attestation — 바뀐 서버의 Tool 비활성 | `test_attestation…` |
| T13 | 마켓플레이스 Tool 독성 설명 | 신규 등록 | 데이터 유출 | 등록 전 Poisoning 스캔 → 격리 | `test_marketplace…` |
| T14 | 과도한 호출·비용 폭주 | 에이전트 루프 | 비용·가용성 | Gateway 분당 한도 · 검증당 예산 라우팅 · 재작성 상한 2회 | OWASP LLM10 |
| T15 | 개인정보가 색인·로그에 남음 | 상담 기록 | 유출 | 색인 전 마스킹(전화·이메일·계좌·주민번호·여권번호) · 챗 질문 마스킹 · 프로필 Tool 은 연락처 미반환 | `test_masking…` |
| T16 | 판독 불가 기록을 근거로 사용 | OCR | 잘못된 검증 | 신뢰도 폴백 → 사람 검토 페이지는 색인 제외 · 조건·2차 확인 | V01 |

남은 위험: 규칙 기반 검증은 현지 실시간 상황(자연재해 발생 직후 등)을 보지 못한다 → 컨설턴트 의견과 '공급사에게 물어볼 질문'으로 보완. 모의 모드 수치는 실제 LLM 연결 시 다시 측정해야 한다.
