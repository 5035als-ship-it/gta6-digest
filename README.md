# gta6-digest

GTA6(Grand Theft Auto VI) 관련 뉴스·커뮤니티 인기글을 하루 한 번 모아 디스코드로 보내는 스케줄러.

- **소스**: 공식 RSS/공개 피드만 사용 (IGN, GameSpot, Kotaku, Polygon, Eurogamer, 인벤, 루리웹, Google 뉴스 RSS(국문/영문, Rockstar Newswire), Reddit r/GTA6 RSS). 봇 차단을 우회하는 스크래핑은 하지 않으며, 막힌 소스는 메시지 하단에 "읽지 못한 소스"로 표시하고 건너뜀.
- **중복 제거**: 보낸 글의 링크·정규화한 제목 해시를 `seen.json`에 30일간 기록 → 다음 날 반복 안 됨. 48시간보다 오래된 글도 제외.
- **실행**: GitHub Actions, 매일 07:47 KST (`.github/workflows/daily.yml`). Actions 예약은 수십 분~몇 시간 지연되거나 드물게 빠질 수 있음. Actions 탭 → *GTA6 daily digest* → *Run workflow*로 수동 실행 가능.
- **비밀값**: 웹후크 URL은 저장소 Secrets의 `DISCORD_WEBHOOK`에만 둠.

로컬 미리보기(전송 안 함): `python3 digest.py --dry-run`
