"""AI 에이전트가 명령줄(``memil``)로 메모를 다루는 문.

앱은 AI 를 부르지 않는다. 사용자가 돌린 에이전트가 이 PC 의 통로(사용자별 파이프)로
요청을 보내면, 떠 있는 앱이 권한을 확인하고 사람이 고칠 때와 같은 길로 처리한다.

- :mod:`app.agent.notation` 본문을 줄 단위의 글로 보여 준다(읽기).
- :mod:`app.agent.edits` 그 줄 번호로 받은 수정을 메모의 편집기에 적용한다(쓰기).
- :mod:`app.agent.policy` 무엇을 해도 되는가(권한, 범위, 한도).
- :mod:`app.agent.journal` 에이전트가 한 일의 기록(되돌리기에 쓴다).
- :mod:`app.agent.bridge` 요청을 받아 위의 것들로 처리한다.
- :mod:`app.agent.channel` 요청과 답을 JSON 한 줄씩 주고받는 통로.
"""
