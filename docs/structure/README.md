# OpenCheck 구조 문서
HTML은 구조(모듈, 흐름, 경계, 연결)의 권위이고, Markdown 명세는 계약(필드, 코드, 한도, 테스트)의 권위다.
`src/`만 수정한다. `index.html`과 `modules/`는 생성물이므로 직접 고치지 않는다.
재생성은 `python3 scripts/build_structure_docs.py`, 최신 여부 확인은 같은 명령에 `--check`를 붙인다.
작성 규칙과 공통 class는 `src/theme.css` 맨 위 주석에, 모듈 목록은 `src/modules.json`에 있다.
