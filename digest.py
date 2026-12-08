"""GTA6 소식 일일 다이제스트.

공식 RSS/공개 피드만 읽고(봇 차단 우회 없음), 처음 보는 GTA6 관련 글을
디스코드 웹후크(환경변수 DISCORD_WEBHOOK)로 보낸다. 이미 보낸 링크는
seen.json에 기록해 다음 날 반복하지 않는다.
"""
import difflib
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

UA = "gta6-digest/1.0 (+https://github.com/5035als-ship-it/gta6-digest; daily RSS reader)"
SEEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seen.json")
MAX_AGE_HOURS = 48        # 이보다 오래된 글은 무시
SEEN_KEEP_DAYS = 30       # 중복 기록 보관 기간
PER_SECTION = 8           # 섹션별 최대 글 수

KEYWORDS = re.compile(
    r"gta\s*-?\s*(6|vi)\b|grand\s+theft\s+auto\s*(6|vi)\b|gta6|지티에이\s*6|gta\s*6",
    re.IGNORECASE,
)

def gnews(q, lang):
    if lang == "ko":
        tail = "hl=ko&gl=KR&ceid=KR:ko"
    else:
        tail = "hl=en-US&gl=US&ceid=US:en"
    return f"https://news.google.com/rss/search?q={urllib.parse.quote(q)}+when:2d&{tail}"

# (섹션, 출처 이름, URL, 키워드 필터 필요 여부)
SOURCES = [
    ("🎮 공식·해외 매체", "Rockstar Newswire", gnews("site:rockstargames.com newswire", "en"), True),
    ("🎮 공식·해외 매체", "IGN", "https://feeds.feedburner.com/ign/games-all", True),
    ("🎮 공식·해외 매체", "GameSpot", "https://www.gamespot.com/feeds/game-news", True),
    ("🎮 공식·해외 매체", "Kotaku", "https://kotaku.com/rss", True),
    ("🎮 공식·해외 매체", "Polygon", "https://www.polygon.com/rss/index.xml", True),
    ("🎮 공식·해외 매체", "Eurogamer", "https://www.eurogamer.net/feed", True),
    ("🎮 공식·해외 매체", "Google News", gnews('"GTA 6" OR "GTA VI" OR "Grand Theft Auto VI"', "en"), True),
    ("🇰🇷 국내 매체", "인벤", "https://www.inven.co.kr/webzine/news/rss.php", True),
    ("🇰🇷 국내 매체", "루리웹", "https://www.ruliweb.com/news/rss", True),
    ("🇰🇷 국내 매체", "Google 뉴스", gnews("GTA6 OR GTA 6 OR 그랜드 테프트 오토 6", "ko"), True),
    ("🔥 커뮤니티 인기글", "Reddit r/GTA6", "https://www.reddit.com/r/GTA6/top/.rss?t=day", False),
]
SECTION_ORDER = ["🎮 공식·해외 매체", "🇰🇷 국내 매체", "🔥 커뮤니티 인기글"]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def strip_html(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def parse_date(s):
    if not s:
        return None
    try:
        d = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


def local(tag):
    return tag.rsplit("}", 1)[-1]


def parse_feed(raw):
    root = ET.fromstring(raw)
    items = []
    for el in root.iter():
        name = local(el.tag)
        if name not in ("item", "entry"):
            continue
        f = {}
        for c in el:
            n = local(c.tag)
            if n == "link":
                f.setdefault("link", c.get("href") or (c.text or "").strip())
            elif n == "source":
                f["source"] = (c.text or "").strip()
            elif n in ("title", "description", "summary", "content", "pubDate", "published", "updated"):
                f.setdefault(n, c.text or "")
        items.append({
            "title": strip_html(f.get("title")),
            "link": (f.get("link") or "").strip(),
            "summary": strip_html(f.get("description") or f.get("summary") or f.get("content")),
            "date": parse_date(f.get("pubDate") or f.get("published") or f.get("updated")),
            "via": f.get("source"),
        })
    return items


def norm_title(t):
    t = re.sub(r"\s+-\s+[^-]+$", "", t)  # Google 뉴스의 " - 매체명" 꼬리 제거
    return re.sub(r"[\W_]+", "", t.lower())


def key(s):
    return hashlib.sha1(s.encode()).hexdigest()[:16]


def shorten(s, n):
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def load_seen():
    try:
        with open(SEEN_FILE, encoding="utf-8") as fp:
            return json.load(fp)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_seen(seen):
    cutoff = time.time() - SEEN_KEEP_DAYS * 86400
    seen = {k: v for k, v in seen.items() if v >= cutoff}
    with open(SEEN_FILE, "w", encoding="utf-8") as fp:
        json.dump(seen, fp, indent=0, sort_keys=True)


def collect(seen):
    now = datetime.now(timezone.utc)
    sections = {s: [] for s in SECTION_ORDER}
    failed = []
    batch_titles = set()
    for section, name, url, need_filter in SOURCES:
        if "news.google.com" in url:
            time.sleep(3)  # 요청 간격을 둬서 과도한 호출 방지
        try:
            items = parse_feed(fetch(url))
        except Exception as e:  # 한 소스가 실패해도 나머지는 계속
            print(f"[warn] {name}: {e}", file=sys.stderr)
            failed.append(name)
            continue
        for it in items:
            if not it["title"] or not it["link"]:
                continue
            if need_filter and not KEYWORDS.search(it["title"]):
                continue
            if it["date"] and now - it["date"] > timedelta(hours=MAX_AGE_HOURS):
                continue
            nt = norm_title(it["title"])
            if key(it["link"]) in seen or key("t:" + nt) in seen:
                continue
            # 같은 사건을 여러 매체가 비슷한 제목으로 낸 경우 하나만
            if any(difflib.SequenceMatcher(None, nt, b).ratio() > 0.6 for b in batch_titles):
                continue
            batch_titles.add(nt)
            src = it["via"] or name
            if name.startswith("Google"):
                if it["via"]:
                    it["title"] = re.sub(r"\s+-\s+" + re.escape(it["via"]) + r"$", "", it["title"])
                    src = f"{it['via']} (via Google 뉴스)"
            summary = it["summary"]
            # Google 뉴스 요약은 제목 반복이라 생략
            if name.startswith("Google") or norm_title(summary).startswith(nt[:20]):
                summary = ""
            if name.startswith("Reddit"):
                summary = ""  # 레딧 RSS 본문은 대부분 링크/이미지 마크업
            it.update(source=src, summary=shorten(summary, 140))
            sections[section].append(it)
    for s in sections:
        sections[s].sort(key=lambda x: x["date"] or now, reverse=True)
    return sections, failed


def build_embeds(sections, failed):
    embeds = []
    for s in SECTION_ORDER:
        items = sections[s][:PER_SECTION]
        if not items:
            continue
        desc = ""
        for it in items:
            t = shorten(it["title"].replace("[", "(").replace("]", ")"), 120)
            line = f"**[{t}]({it['link']})**\n└ {it['source']}"
            if it["summary"]:
                line += f" · {it['summary']}"
            nxt = (desc + "\n\n" + line) if desc else line
            if len(nxt) > 4000:  # 디스코드 embed 설명 한도(4096)
                break
            desc = nxt
        embeds.append({"title": s, "description": desc, "color": 0xE6007E})
    return embeds


def send(webhook, content, embeds):
    body = json.dumps({"username": "GTA6 소식", "content": content, "embeds": embeds}).encode()
    req = urllib.request.Request(
        webhook, data=body, headers={"Content-Type": "application/json", "User-Agent": UA}
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status


def main():
    webhook = os.environ.get("DISCORD_WEBHOOK")
    dry = "--dry-run" in sys.argv
    if not webhook and not dry:
        sys.exit("DISCORD_WEBHOOK 환경변수가 없습니다.")
    seen = load_seen()
    sections, failed = collect(seen)
    total = sum(len(v[:PER_SECTION]) for v in sections.values())
    today = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d")
    if total:
        content = f"📰 **GTA6 데일리 소식** ({today}) — 새 글 {total}건"
    else:
        content = f"📰 **GTA6 데일리 소식** ({today}) — 지난 하루 새 소식이 없습니다."
    if failed:
        content += f"\n-# 읽지 못한 소스: {', '.join(failed)}"
    embeds = build_embeds(sections, failed)
    if dry:
        print(content)
        print(json.dumps(embeds, ensure_ascii=False, indent=1))
        return
    send(webhook, content, embeds)
    ts = time.time()
    for s in SECTION_ORDER:
        for it in sections[s][:PER_SECTION]:
            seen[key(it["link"])] = ts
            seen[key("t:" + norm_title(it["title"]))] = ts
    save_seen(seen)
    print(f"sent {total} items")


if __name__ == "__main__":
    main()
