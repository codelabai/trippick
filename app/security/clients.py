"""로그인 창(OAuth 클라이언트)과 역할의 대응. (Day012 audience 바인딩, Day013 Confused Deputy)

상용 서비스는 고객 채널과 임직원 업무 시스템의 입구를 나눈다. 여기서는 그 분리를 클라이언트 두 개로 표현한다.
- 고객 앱(trippick-app): 고객만 로그인할 수 있다
- 임직원 콘솔(trippick-desk): 임직원만 로그인할 수 있다
인가 서버는 로그인 때, API 는 요청마다 '토큰을 받은 클라이언트가 그 역할의 입구인가'를 확인한다.
"""
APP_CLIENT = "trippick-app"
DESK_CLIENT = "trippick-desk"
STAFF_ROLES = frozenset({"appraiser", "auditor", "counselor", "ops"})
CLIENT_ROLES = {APP_CLIENT: frozenset({"customer"}), DESK_CLIENT: STAFF_ROLES}


def client_for(role: str) -> str:
    return APP_CLIENT if role == "customer" else DESK_CLIENT
