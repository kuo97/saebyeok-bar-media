# -*- coding: utf-8 -*-
"""새벽 철학바 인스타 릴스 + 쓰레드 클라우드 발행 (2026-12-11) — GitHub Actions 에서 돈다.
피식니혼고와 찬작스튜디오의 cloud_publish.py 를 이 계정에 맞게 줄인 것. 두 계정과 토큰 저장소가 완전히 따로다.

큐 = 이 저장소의 초안(draft) 릴리스. 초안은 저장소 권한자만 보인다 (발행 전 영상과 글이 새지 않는다).
  태그 q-<폴더해시>, 본문 JSON {name, due, channels, instagram, threads, done}, 첨부 video.mp4.
  노트북의 올리기.py 가 만든다.
  넘겨 보는 카드(12-16)는 본문에 images=장 수, 첨부 01.jpg 02.jpg ... (video.mp4 없음). 인스타에만 올린다.
실행: 발행 시각(due)이 지났고 3시간 안이면 올린다. 넘었으면 올리지 않고 missed 로 남긴다.
채널마다 따로 처리한다: 인스타가 실패해도 쓰레드는 시도하고 반대도 같다. 올린 채널은 초안에 바로 적어서 두 번 올리지 않는다.
영상 공개 주소는 media/ 에 잠깐 올려 원본 주소(raw)로 열고 게시 뒤 지운다.
결과는 log.json. 비밀값 IG_TOKEN, THREADS_TOKEN = 장기 토큰 문자열.
"""
import datetime as dt, json, os, subprocess, sys, time, urllib.parse, urllib.request, urllib.error

REPO = os.environ.get("GITHUB_REPOSITORY", "kuo97/saebyeok-bar-media")
OWNER, NAME = REPO.split("/")
GH = os.environ.get("GITHUB_TOKEN", "")
IG = (os.environ.get("IG_TOKEN") or "").replace("\ufeff", "").strip()        # 윈도우 PowerShell 로 등록하면 BOM 이 붙는다
TH = (os.environ.get("THREADS_TOKEN") or "").replace("\ufeff", "").strip()
IG_API = "https://graph.instagram.com/v21.0/"
TH_API = "https://graph.threads.net/v1.0/"
PAGES = "https://%s.github.io/%s/" % (OWNER.lower(), NAME)
KST = dt.timezone(dt.timedelta(hours=9))
LOG = "log.json"
LATE = dt.timedelta(hours=3)


def now():
    return dt.datetime.now(KST)


def gh(method, path, body=None):
    url = "https://api.github.com/repos/%s/%s" % (REPO, path)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        t = r.read().decode()
        return json.loads(t) if t else {}


def api(base, tok, path, data=None):
    """토큰은 본문과 주소로만 보내고 오류에는 응답 본문만 남긴다."""
    if data is None:
        req = urllib.request.Request(base + path + ("&" if "?" in path else "?") + "access_token=" + tok)
    else:
        req = urllib.request.Request(base + path, data=urllib.parse.urlencode(dict(data, access_token=tok)).encode())
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError("API %s: %s" % (e.code, e.read().decode()[:400]))


def ig(path, data=None):
    return api(IG_API, IG, path, data)


def th(path, data=None):
    return api(TH_API, TH, path, data)


def git(*a):
    return subprocess.run(["git"] + list(a), capture_output=True, text=True)


def commit_push(paths, msg):
    git("add", "-A", *paths)
    if not git("status", "--porcelain", *paths).stdout.strip():
        return
    git("commit", "-q", "-m", msg)
    for _ in range(4):
        if git("push", "-q").returncode == 0:
            return
        git("pull", "-q", "--rebase")
    raise RuntimeError("git push 실패: " + msg)


def pages_build():
    try:
        gh("POST", "pages/builds")
    except Exception as e:
        print("  pages 빌드 요청 실패(무시):", e)


def host_raw(local, name):
    os.makedirs("media", exist_ok=True)
    os.replace(local, "media/" + name)
    commit_push(["media"], "media: " + name)
    url = "https://raw.githubusercontent.com/%s/main/media/%s" % (REPO, name)
    for _ in range(24):
        try:
            if urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=15).status == 200:
                return url
        except Exception:
            pass
        time.sleep(5)
    raise RuntimeError("원본 주소가 2분 안에 안 열렸다")


def unhost(name):
    p = "media/" + name
    if os.path.exists(p):
        os.remove(p)
        commit_push(["media"], "media: remove " + name)
        pages_build()


def host_cards(rel, n):
    """카드 n 장을 커밋 한 번으로 올리고 (이름 목록, 주소 목록)을 돌려준다."""
    os.makedirs("media", exist_ok=True)
    names = ["%d_%s_%02d.jpg" % (int(time.time()), rel["tag_name"], i + 1) for i in range(n)]
    for i, nm in enumerate(names):
        os.replace(download(rel, "%02d.jpg" % (i + 1), "_c%02d.jpg" % (i + 1)), "media/" + nm)
    commit_push(["media"], "media: %s cards %d" % (rel["tag_name"], n))
    urls = ["https://raw.githubusercontent.com/%s/main/media/%s" % (REPO, nm) for nm in names]
    for u in urls:
        for _ in range(24):
            try:
                if urllib.request.urlopen(urllib.request.Request(u, method="HEAD"), timeout=15).status == 200:
                    break
            except Exception:
                pass
            time.sleep(5)
        else:
            unhost_cards(names)
            raise RuntimeError("카드 원본 주소가 2분 안에 안 열렸다")
    return names, urls


def unhost_cards(names):
    for nm in names:
        if os.path.exists("media/" + nm):
            os.remove("media/" + nm)
    commit_push(["media"], "media: remove cards")
    pages_build()


def download(rel, asset="video.mp4", out="_dl.mp4"):
    a = [x for x in rel.get("assets", []) if x["name"] == asset]
    if not a:
        raise RuntimeError(asset + " 첨부 없음")
    r = subprocess.run(["curl", "-sSL", "--fail", "-o", out, "-H", "Authorization: Bearer " + GH,
                        "-H", "Accept: application/octet-stream", a[0]["url"]], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(asset + " 내려받기 실패: " + r.stderr[-200:])
    return out


def _ig_container(p, gap=10):
    """컨테이너를 만들고 처리가 끝날 때까지 기다려 id 를 돌려준다."""
    c = ig("me/media", p)
    for _ in range(60):
        time.sleep(gap)
        st = ig(c["id"] + "?fields=status_code,status")
        if st.get("status_code") == "FINISHED":
            return c["id"]
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError("인스타 처리 실패: %s" % st.get("status"))
    raise RuntimeError("인스타 처리 시간 초과")


def publish_instagram(url, caption, cover=None):
    p = {"media_type": "REELS", "video_url": url, "caption": caption, "share_to_feed": "true"}
    if cover:
        p["cover_url"] = cover
        try:
            cid = _ig_container(p)
        except Exception as e:                              # 표지는 덤 - 만들기나 처리 어느 단계에서 막혀도 표지 없이 다시
            print("  표지 지정 실패 - 표지 없이 다시 올림:", str(e)[:200])
            p.pop("cover_url")
            cid = _ig_container(p)
    else:
        cid = _ig_container(p)
    return ig("me/media_publish", {"creation_id": cid})["id"]


def carousel_container(urls, caption):
    """카드마다 낱장 컨테이너를 만들고 순서대로 묶는다. 게시는 하지 않는다."""
    kids = [_ig_container({"image_url": u, "is_carousel_item": "true"}, 3) for u in urls]
    return _ig_container({"media_type": "CAROUSEL", "children": ",".join(kids), "caption": caption}, 5)


def publish_threads(url, text):
    c = th("me/threads", {"media_type": "VIDEO", "video_url": url, "text": text})
    for _ in range(60):
        time.sleep(10)
        st = th(c["id"] + "?fields=status,error_message")
        if st.get("status") == "FINISHED":
            break
        if st.get("status") in ("ERROR", "EXPIRED"):
            raise RuntimeError("쓰레드 처리 실패: %s" % st.get("error_message"))
    else:
        raise RuntimeError("쓰레드 처리 10분 초과")
    return th("me/threads_publish", {"creation_id": c["id"]})["id"]


def record(m, channel, status, **kw):
    try:
        L = json.load(open(LOG, encoding="utf-8"))
    except Exception:
        L = {"entries": []}
    e = {"name": m["name"], "channel": channel, "due": m["due"], "status": status, "at": now().strftime("%Y-%m-%dT%H:%M:%S+09:00")}
    e.update({k: v for k, v in kw.items() if v})
    L["entries"] = (L["entries"] + [e])[-500:]
    json.dump(L, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    commit_push([LOG], "log: %s %s %s" % (m["name"], channel, status))


def patch_body(rel, m):
    gh("PATCH", "releases/%d" % rel["id"], {"body": json.dumps(m, ensure_ascii=False), "tag_name": rel["tag_name"]})


def run(force=None):
    rels = gh("GET", "releases?per_page=100")
    q = sorted([r for r in rels if r.get("draft") and (r.get("tag_name") or "").startswith("q-")],
               key=lambda r: json.loads(r["body"])["due"])
    t = now()
    print("큐 %d건 / 지금 %s KST" % (len(q), t.strftime("%m-%d %H:%M")))
    for rel in q:
        m = json.loads(rel["body"])
        todo = [c for c in m["channels"] if not m["done"].get(c)]
        if not todo:
            gh("DELETE", "releases/%d" % rel["id"])
            continue
        due = dt.datetime.fromisoformat(m["due"])
        if force and m["name"] != force:
            continue
        if not force:
            if t < due:
                wait = (due - t).total_seconds()
                if wait > 600:
                    continue
                print("  %s 발행 시각까지 %d초 대기" % (m["name"], wait))
                time.sleep(wait)
            elif t - due > LATE:
                if not m.get("missed"):
                    print("  %s 3시간 넘게 지났다(%s) - 올리지 않음" % (m["name"], m["due"]))
                    for c in todo:
                        record(m, c, "missed", error="발행 시각에서 3시간 넘게 지나 자동 발행 안 함")
                    m["missed"] = True
                    patch_body(rel, m)
                continue
        print("== %s (%s) %s" % (m["name"], "+".join(todo), m["due"]))
        name = "%d_%s.mp4" % (int(time.time()), rel["tag_name"])
        cname, cover_url, cards = None, None, []
        try:
            if m.get("images"):
                cards, urls = host_cards(rel, m["images"])
                url = None
            else:
                url = host_raw(download(rel), name)
            if m.get("cover") and "인스타" in todo:           # 표지는 덤이다 - 실패해도 영상은 올린다
                try:
                    cname = "%d_%s_cover.jpg" % (int(time.time()), rel["tag_name"])
                    cover_url = host_raw(download(rel, "cover.jpg", "_cover.jpg"), cname)
                except Exception as e:
                    print("  표지 준비 실패 - 표지 없이 올림:", e)
                    cover_url = None
            for c in todo:
                try:
                    if m.get("images"):
                        if c != "인스타":
                            raise RuntimeError("넘겨 보는 카드는 인스타만 올린다")
                        mid = ig("me/media_publish", {"creation_id": carousel_container(urls, m["instagram"])})["id"]
                    elif c == "인스타":
                        mid = publish_instagram(url, m["instagram"], cover_url)
                    else:
                        mid = publish_threads(url, m["threads"])
                    m["done"][c] = mid
                    patch_body(rel, m)                    # 채널 하나 끝날 때마다 적는다 (중간에 죽어도 두 번 안 올림)
                    record(m, c, "published", media_id=mid)
                    print("  [OK] %s %s" % (c, mid))
                except Exception as e:
                    print("  [실패] %s: %s" % (c, e))
                    record(m, c, "failed", error=str(e)[:300])
        except Exception as e:
            print("  [실패] 영상이나 카드 준비: %s" % e)
            for c in todo:
                record(m, c, "failed", error=str(e)[:300])
        finally:
            unhost(name)
            if cards:
                unhost_cards(cards)
            if cname:
                unhost(cname)
        if all(m["done"].get(c) for c in m["channels"]):
            gh("DELETE", "releases/%d" % rel["id"])
            print("  큐에서 삭제")
        return                                            # 한 번에 1편만


def test_hosting():
    """게시 없이 토큰과 호스팅만 시험한다 (mode=test)."""
    if IG:
        print("[OK] 인스타 계정:", ig("me?fields=username").get("username"))
    else:
        print("[없음] IG_TOKEN")
    if TH:
        print("[OK] 쓰레드 계정:", th("me?fields=username").get("username"))
    else:
        print("[없음] THREADS_TOKEN")
    open("_t.txt", "w").write("ok")
    name = "%d_hosting-test.txt" % int(time.time())
    try:
        host_raw("_t.txt", name)
        print("[OK] 호스팅 시험 통과(raw)")
    finally:
        unhost(name)


def test_cards(name):
    """큐에 있는 카드 편을 인스타가 받아 주는지 묶음 직전까지만 시험한다. 게시하지 않고 큐도 그대로 둔다 (mode=test-cards)."""
    for rel in gh("GET", "releases?per_page=100"):
        if not (rel.get("draft") and (rel.get("tag_name") or "").startswith("q-")):
            continue
        m = json.loads(rel["body"])
        if m["name"] != name or not m.get("images"):
            continue
        cards, urls = host_cards(rel, m["images"])
        try:
            print("[OK] 카드 %d장 묶음 준비됨, 게시 안 함: %s" % (len(urls), carousel_container(urls, m["instagram"])))
        finally:
            unhost_cards(cards)
        return
    raise SystemExit("큐에 이 카드 편이 없다: " + str(name))


if __name__ == "__main__":
    git("config", "user.name", "saebyeok-cloud")
    git("config", "user.email", "actions@users.noreply.github.com")
    mode = sys.argv[1] if len(sys.argv) > 1 else "run"
    if mode == "test":
        test_hosting()
    elif mode == "test-cards":
        test_cards(sys.argv[2] if len(sys.argv) > 2 else None)
    else:
        run(force=(sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] else None))
