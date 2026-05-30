# KT WIZ LIVE — 실시간 분석 대시보드

KBO KT 위즈 전용 실시간 분석 대시보드.
다음스포츠 · 네이버스포츠 · KBO 공식기록에서 실시간 데이터를 수집해 보여줍니다.

- 순위 / 승패 / 최근 흐름
- 최근 경기 결과 + 향후 일정 + 다음 경기 카운트다운
- 타자 · 투수 핵심 기록 (탭으로 정렬)
- 팀 타격/투구 지표
- 자동 생성 이슈 카드
- 60초 자동 갱신

**의존성 없음** — Python 표준 라이브러리만 사용합니다.

## 로컬 실행

```bash
python server.py
# http://localhost:8080
```

## 클라우드 배포 (Render, 무료, 항상 켜짐)

1. 이 폴더를 GitHub 저장소에 올립니다.
2. https://render.com → New + → Blueprint → 해당 저장소 선택.
3. `render.yaml`을 자동 인식 → Apply.
4. 몇 분 뒤 `https://kt-wiz-live.onrender.com` 형태의 공개 주소가 생성됩니다.

> Render 무료 플랜은 15분간 접속이 없으면 잠들고, 다음 접속 시 깨어나는 데 약 30~50초가 걸립니다.

## 데이터 출처
- 순위 / 팀 누적 스탯: 다음스포츠 (sports.daum.net)
- 경기 일정 / 결과: 네이버스포츠 (api-gw.sports.naver.com)
- 투수 개인 기록: KBO 공식 (koreabaseball.com)

비공식 팬 제작 사이트입니다.
