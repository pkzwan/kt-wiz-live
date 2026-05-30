# -*- coding: utf-8 -*-
"""
KT WIZ 실시간 대시보드 백엔드
- 다음스포츠 / 네이버스포츠의 공개 JSON 엔드포인트를 서버에서 프록시·집계
- 같은 출처(localhost)로 JSON 제공 → 브라우저 CORS 문제 없음
- 60초 캐시로 원본 사이트 부하 최소화
순수 표준 라이브러리만 사용 (외부 패키지 불필요)
"""
import json
import os
import re
import time
import threading
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get("PORT", 8080))  # 클라우드(Render 등)는 PORT 환경변수 주입
SEASON = "2026"
KT_TEAM_ID = 394601            # 다음 KT teamId
KT_CODE = "KT"
BASE_DIR = Path(__file__).resolve().parent

DAUM_HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://sports.daum.net/"}
NAVER_HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://m.sports.naver.com/"}
KBO_HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.koreabaseball.com/"}

# 팀별 대표색 (시각화용)
TEAM_COLORS = {
    "KT": "#000000", "SS": "#074CA1", "LG": "#C30452", "OB": "#1A1748",
    "두산": "#1A1748", "NC": "#315288", "SK": "#CE0E2D", "SSG": "#CE0E2D",
    "HT": "#EA0029", "KIA": "#EA0029", "HH": "#FF6600", "한화": "#FF6600",
    "WO": "#820024", "키움": "#820024", "LT": "#041E42", "롯데": "#041E42",
    "삼성": "#074CA1",
}

# ── 캐시 ──
_cache = {"data": None, "ts": 0}
_lock = threading.Lock()
CACHE_TTL = 60  # 초


def fetch_json(url, headers):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_html(url, headers):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8", "ignore")


def get_kt_pitchers():
    """KBO 공식 투수 기록(규정이닝)에서 KT 투수만 추출.
    컬럼: 순위,선수명,팀명,ERA,G,W,L,SV,HLD,WPCT,IP,H,HR,BB,HBP,SO,R,ER,WHIP"""
    html = fetch_html(
        "https://www.koreabaseball.com/Record/Player/PitcherBasic/Basic1.aspx",
        KBO_HDR)
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)
    out = []
    for r in rows:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)
        txt = [re.sub(r"<[^>]+>", "", c).strip() for c in cells]
        if len(txt) < 19 or txt[2] != "KT":
            continue
        def num(i, f=float):
            try:
                return f(txt[i])
            except (ValueError, IndexError):
                return 0
        out.append({
            "name": txt[1], "pos": "투수",
            "era": num(3), "g": int(num(4, int)), "w": int(num(5, int)),
            "l": int(num(6, int)), "sv": int(num(7, int)), "hld": int(num(8, int)),
            "ip": txt[10], "so": int(num(15, int)), "whip": num(18),
        })
    return out


def get_standings():
    """리그 전체 순위 + 각 팀 누적 타격/투구 스탯."""
    url = (f"https://sports.daum.net/prx/hermes/api/team/rank.json"
           f"?leagueCode=kbo&seasonKey={SEASON}&page=1")
    d = fetch_json(url, DAUM_HDR)
    teams = []
    kt_stat = None
    for t in d["list"]:
        rk = t["rank"]
        st = t["stat"]
        code = t.get("cpTeamId") or t["shortName"]
        row = {
            "rank": rk["rank"],
            "team": t["shortName"],
            "code": code,
            "logo": t.get("imageUrl", ""),
            "g": rk["game"], "w": rk["win"], "l": rk["loss"], "d": rk["draw"],
            "wpct": rk["wpct"], "gb": rk["gb"], "streak": rk.get("streak", ""),
            "color": TEAM_COLORS.get(code, TEAM_COLORS.get(t["shortName"], "#888")),
        }
        teams.append(row)
        if t.get("teamId") == KT_TEAM_ID or code == KT_CODE:
            kt_stat = st
    teams.sort(key=lambda x: x["rank"])
    return teams, kt_stat


def get_games():
    """KT 최근 경기 결과 + 다음 경기."""
    today = time.strftime("%Y-%m-%d")
    # 최근 21일 ~ 향후 14일
    frm = time.strftime("%Y-%m-%d", time.localtime(time.time() - 21 * 86400))
    to = time.strftime("%Y-%m-%d", time.localtime(time.time() + 14 * 86400))
    url = (f"https://api-gw.sports.naver.com/schedule/games"
           f"?fields=basic&upperCategoryId=kbaseball&categoryId=kbo"
           f"&fromDate={frm}&toDate={to}&size=500")
    d = fetch_json(url, NAVER_HDR)
    games = d["result"]["games"]
    kt_games = [g for g in games
                if g["homeTeamCode"] == KT_CODE or g["awayTeamCode"] == KT_CODE]

    finished, upcoming = [], []
    for g in kt_games:
        is_home = g["homeTeamCode"] == KT_CODE
        kt_score = g["homeTeamScore"] if is_home else g["awayTeamScore"]
        opp_score = g["awayTeamScore"] if is_home else g["homeTeamScore"]
        opp_name = g["awayTeamName"] if is_home else g["homeTeamName"]
        opp_code = g["awayTeamCode"] if is_home else g["homeTeamCode"]
        opp_logo = (g.get("awayTeamEmblemUrl") if is_home
                    else g.get("homeTeamEmblemUrl"))
        status = g["statusCode"]
        item = {
            "date": g["gameDate"],
            "datetime": g["gameDateTime"],
            "isHome": is_home,
            "ktScore": kt_score, "oppScore": opp_score,
            "opp": opp_name, "oppCode": opp_code, "oppLogo": opp_logo,
            "status": status, "statusInfo": g.get("statusInfo", ""),
            "cancel": g.get("cancel", False),
            "suspended": g.get("suspended", False),
        }
        if g.get("cancel"):
            continue  # 취소 경기는 제외
        if status == "RESULT":
            if kt_score > opp_score:
                item["result"] = "W"
            elif kt_score < opp_score:
                item["result"] = "L"
            else:
                item["result"] = "T"
            finished.append(item)
        elif status in ("BEFORE", "READY"):
            upcoming.append(item)
        else:  # LIVE 등
            item["result"] = "LIVE"
            upcoming.append(item)

    finished.sort(key=lambda x: x["datetime"])
    upcoming.sort(key=lambda x: x["datetime"])
    return finished, upcoming


def get_player_leaders():
    """리그 기록 순위에서 KT 선수만 추출 (각 선수 전체 스탯 포함)."""
    def fetch_all(stat_type, max_pages=3):
        out = []
        for p in range(1, max_pages + 1):
            url = (f"https://sports.daum.net/prx/hermes/api/person/rank.json"
                   f"?leagueCode=kbo&seasonKey={SEASON}&type={stat_type}&page={p}")
            try:
                d = fetch_json(url, DAUM_HDR)
            except Exception:
                break
            lst = d.get("list", [])
            out.extend(lst)
            paging = d.get("pagingInfo", {})
            if p * paging.get("pageSize", 20) >= paging.get("totalCount", 0):
                break
        return out

    def kt_players(stat_type):
        result = {}
        for pl in fetch_all(stat_type):
            if pl.get("teamId") != KT_TEAM_ID:
                continue
            pid = pl["personId"]
            st = pl["stat"]
            result[pid] = {
                "name": pl["nameKo"],
                "num": pl.get("backNumber", ""),
                "pos": pl.get("position", {}).get("name", ""),
                "leagueRank": st.get("rank"),
                "stat": st,
            }
        return result

    # 타자: 다음스포츠 규정타석 리더보드에서 KT 선수 추출
    hitters = kt_players("batAvg")

    def fmt_hitter(info):
        s = info["stat"]
        return {
            "name": info["name"], "num": info["num"], "pos": info["pos"],
            "avg": s.get("batAvg", 0), "hr": s.get("batHr", 0),
            "rbi": s.get("batRbi", 0), "obp": s.get("batObp", 0),
            "ops": s.get("batOps", 0), "h": s.get("batH", 0),
            "sb": s.get("batSb", 0), "r": s.get("batR", 0),
            "g": s.get("batGp", 0),
        }

    return [fmt_hitter(h) for h in hitters.values()]


def build_payload():
    teams, kt_stat = get_standings()
    finished, upcoming = get_games()
    hitters = get_player_leaders()
    try:
        pitchers = get_kt_pitchers()
    except Exception:
        pitchers = []

    kt_row = next((t for t in teams if t["code"] == KT_CODE), None)

    # 최근 10경기 결과 (W/L/T)
    recent = [g["result"] for g in finished if g.get("result") in ("W", "L", "T")][-10:]

    team_summary = None
    if kt_stat:
        team_summary = {
            "avg": kt_stat.get("batAvg"), "obp": kt_stat.get("batObp"),
            "slg": kt_stat.get("batSlg"), "ops": kt_stat.get("batOps"),
            "hr": kt_stat.get("batHr"), "runs": kt_stat.get("batR"),
            "era": kt_stat.get("pitEra"), "whip": kt_stat.get("pitWhip"),
            "so": kt_stat.get("pitSo"), "qs": kt_stat.get("pitQs"),
            "sv": kt_stat.get("pitSv"), "hld": kt_stat.get("pitHld"),
            "err": kt_stat.get("fldErr"),
        }

    return {
        "updatedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "season": SEASON,
        "kt": kt_row,
        "teams": teams,
        "teamStat": team_summary,
        "recent": recent,
        "finished": finished[-12:],
        "upcoming": upcoming[:5],
        "hitters": hitters,
        "pitchers": pitchers,
    }


def get_data(force=False):
    with _lock:
        now = time.time()
        if force or _cache["data"] is None or now - _cache["ts"] > CACHE_TTL:
            try:
                _cache["data"] = build_payload()
                _cache["ts"] = now
            except Exception as e:
                if _cache["data"] is None:
                    return {"error": str(e)}
        return _cache["data"]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass  # 콘솔 조용히

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/all":
            force = "force=1" in self.path
            self._send(200, json.dumps(get_data(force), ensure_ascii=False))
            return
        if path in ("/", "/index.html"):
            f = BASE_DIR / "index.html"
            if f.exists():
                self._send(200, f.read_bytes(), "text/html; charset=utf-8")
            else:
                self._send(404, "index.html not found", "text/plain; charset=utf-8")
            return
        # 기타 정적 파일
        target = (BASE_DIR / path.lstrip("/")).resolve()
        if str(target).startswith(str(BASE_DIR)) and target.is_file():
            ctype = "text/plain; charset=utf-8"
            if target.suffix == ".css":
                ctype = "text/css; charset=utf-8"
            elif target.suffix == ".js":
                ctype = "application/javascript; charset=utf-8"
            self._send(200, target.read_bytes(), ctype)
            return
        self._send(404, "Not Found", "text/plain; charset=utf-8")


def main():
    print(f"KT WIZ 대시보드 서버 시작 → http://localhost:{PORT}")
    print("초기 데이터 수집 중...")
    try:
        d = get_data(force=True)
        if "error" in d:
            print("경고: 초기 수집 실패 -", d["error"])
        else:
            print(f"수집 완료 (업데이트: {d['updatedAt']})")
            if d.get("kt"):
                k = d["kt"]
                print(f"  KT 현재 {k['rank']}위  {k['w']}승 {k['l']}패 {k['d']}무  승률 {k['wpct']}")
    except Exception as e:
        print("초기화 오류:", e)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n서버 종료")
        server.shutdown()


if __name__ == "__main__":
    main()
