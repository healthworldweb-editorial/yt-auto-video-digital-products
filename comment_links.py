#!/usr/bin/env python3
"""The link comment every video carries (owner rules 2026-12-20, 2026-12-28, 2026-12-31).

Rules this file implements:
- Every video carries one comment. The link comes from content/offers.json (the
  exact saved affiliate hoplink) and/or from a matching article of ours on one of
  the three approved sites. Nothing is invented here: a URL is used only when it
  came from offers.json or from our own sitemap, and only from an approved host.
- Comment order: the link line first (affiliate link when there is one, then the
  article line below it), the disclosure sentence as the very last line.
- A topic with links=false gets the matching article of ours. If no article of
  ours matches the video's topic closely enough, no comment is posted and the
  slot is kept in retry (content/comment_retry.json) with the reason - never a
  guessed link, never a bare disclosure-only comment.

  python3 comment_links.py --title "how to store coffee" --topic-id 88
  python3 comment_links.py --retry            # re-try queued comments
  python3 comment_links.py --backfill         # post on VIDEO_IDS (old videos)
"""
import json
import os
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
OFFERS = ROOT / "content" / "offers.json"
CACHE = ROOT / "content" / "articles-cache.json"
RETRY = ROOT / "content" / "comment_retry.json"

AFFILIATE_TAIL = ("Affiliate disclosure: the link above is an affiliate link, so we may "
                  "earn a commission if you buy through it, at no extra cost to you. "
                  "Check the seller's page and its current terms yourself.")
RELATED_TAIL = ("Educational link: our own guide, written from public label, price and "
                "document information. Not medical or financial advice.")

# The three approved sites (owner rule: an article of ours on any of the three).
APPROVED_ARTICLE_HOSTS = ("healthworldweb.com", "www.healthworldweb.com",
                          "healthysupplements.us", "www.healthysupplements.us",
                          "miaxxx.us", "www.miaxxx.us",
                          # Owner approved the github.io guides as an article source for
                          # this channel on 2026-12-31 ("اوك", 15:33 Riyadh), until the
                          # three sites carry digital-product content.
                          "healthworldweb-editorial.github.io")
SITEMAPS = ("https://www.healthworldweb.com/post-sitemap.xml",
            "https://www.healthysupplements.us/post-sitemap.xml",
            "https://miaxxx.us/post-sitemap.xml",
            "https://healthworldweb-editorial.github.io/sitemap.xml")

# Never an article: site furniture that also lives in a post sitemap.
NOT_ARTICLES = ("privacy-policy", "affiliate-disclosure", "disclosure", "contact",
                "about", "terms", "cookie", "dmca", "sitemap")

# Words that say nothing about what an article is about. A match needs at least
# one shared word that is not in here.
GENERIC = set("""review reviews guide guides best how what why when where which who
check checking label labels supplement supplements video videos article articles
product products price prices buy buying cost costs vs and the a an to for of in on
with your you it is are do does at by from that this be or not no way ways should
can could would will make making made get getting got use using used step steps
before after first then than more most less test testing level levels file files
beginners beginner draft drafting plain section sections sort sorting organize
organizing storage space password protection email form page pages set setup
schedule daily work day days creator creators line lines""".split())


def _log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- offers.json
def _entries(topic_id=None):
    if not OFFERS.is_file():
        return []
    data = json.loads(OFFERS.read_text())
    by_topic = data.get("by_topic") or {}
    if topic_id is not None and str(topic_id) in by_topic:
        return by_topic[str(topic_id)]
    return data.get("default") or []


def _approved_article(link):
    host = urllib.parse.urlsplit(link).netloc.lower()
    return host in APPROVED_ARTICLE_HOSTS


# ------------------------------------------------------- our own article list
def _slug_title(url):
    """A readable title from the URL slug - the only title we can prove we own."""
    path = urllib.parse.urlsplit(url).path.strip("/")
    slug = path.rsplit("/", 1)[-1] if path else ""
    slug = re.sub(r"\.(html?|php|aspx?)$", "", slug)
    words = [w for w in re.split(r"[-_]+", slug) if w]
    out = []
    for i, w in enumerate(words):
        out.append(w.capitalize() if (i == 0 or w.lower() not in
                                      ("a", "an", "the", "and", "or", "of", "to", "for", "in", "on", "vs")) else w.lower())
    return " ".join(out)


def _parse_sitemap(xml):
    urls = re.findall(r"<loc>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</loc>", xml, re.S)
    out = []
    for u in urls:
        u = u.strip()
        if not _approved_article(u):
            continue
        slug = urllib.parse.urlsplit(u).path.strip("/").rsplit("/", 1)[-1].lower()
        if not slug or any(bad in slug for bad in NOT_ARTICLES):
            continue
        out.append({"title": _slug_title(u), "url": u,
                    "site": urllib.parse.urlsplit(u).netloc.lower().replace("www.", "")})
    return out


def load_catalog(refresh=False):
    """Our articles, from the three sites' post sitemaps; cache file when the net is out.

    A failed fetch never fails the run: the cached list is used, and an empty list
    means "no article can be matched", which lands in retry rather than a guess.
    """
    if not refresh and CACHE.is_file():
        try:
            data = json.loads(CACHE.read_text())
            if data.get("articles"):
                return data["articles"]
        except Exception:
            pass
    articles, errors = [], []
    for sm in SITEMAPS:
        try:
            req = urllib.request.Request(sm, headers={"User-Agent": "Mozilla/5.0 (comment_links)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                xml = r.read().decode("utf-8", "replace")
            got = _parse_sitemap(xml)
            _log("comment_links: %s -> %d articles" % (sm, len(got)))
            articles.extend(got)
        except Exception as e:
            errors.append("%s: %s" % (sm, str(e)[:120]))
            _log("comment_links: sitemap unavailable %s (%s)" % (sm, str(e)[:120]))
    if articles:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps({"generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                     "sources": list(SITEMAPS), "errors": errors,
                                     "articles": articles}, indent=1))
        return articles
    if CACHE.is_file():
        try:
            return json.loads(CACHE.read_text()).get("articles") or []
        except Exception:
            return []
    return []


# ------------------------------------------------------------------- matching
def _tokens(text):
    return [w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w]


def match_article(topic_title, articles):
    """Best article of ours for this topic, or None. Deterministic and explainable.

    The article has to be mostly about a word the topic is about: every specific
    (non-filler) word in the article title, at most four of them, and at least 60%
    of them shared with the topic title. Filler words alone never make a match -
    "how to test X" must not pull "how to test cortisol levels" - because a wrong
    link is worse than no comment, which is why an unmatched topic goes to retry.
    """
    topic_all = set(_tokens(topic_title))
    if not topic_all or not articles:
        return None
    scored = []
    for a in articles:
        words = set(_tokens(a["title"]))
        specific = words - GENERIC
        if not specific or len(specific) > 4:
            continue
        shared = specific & topic_all
        if not shared:
            continue
        coverage = len(shared) / len(specific)
        if coverage < 0.6:
            continue
        scored.append((coverage, len(shared), len(words), a["url"], a, sorted(shared)))
    if not scored:
        return None
    scored.sort(key=lambda x: (-x[0], -x[1], x[2], x[3]))
    cov, nshared, _, url, article, shared = scored[0]
    _log("comment_links: matched %r on %s (shared: %s, coverage %.2f)"
         % (article["title"], url, ", ".join(shared), cov))
    return article


# -------------------------------------------------------------- comment build
def build_comment(topic_title, topic_id=None, links=False):
    """Return {"ok", "text", "reason", "article"}; text is None when a retry is due."""
    entries = [e for e in _entries(topic_id) if e.get("link")]
    from_topic = topic_id is not None and str(topic_id) in ((json.loads(OFFERS.read_text()).get("by_topic") or {}) if OFFERS.is_file() else {})
    aff = [e for e in entries if e.get("kind") == "affiliate"]
    art = []
    for e in entries:
        if e.get("kind") == "affiliate":
            continue
        if _approved_article(e["link"]):
            art.append({"title": e.get("name") or _slug_title(e["link"]), "url": e["link"],
                        "topic_specific": from_topic})
        else:
            _log("comment_links: dropping article link %s (host is not one of our sites)" % e["link"])

    if links or aff:
        # Affiliate path: the saved hoplink first, our article line below it.
        if not art:
            hit = match_article(topic_title, load_catalog())
            if hit:
                art = [hit]
        lines = ["Official website: %s" % e["link"] for e in aff]
        lines += [e["name"] for e in aff if e.get("name")]
        lines += ["Related article: %s - %s" % (a["title"], a["url"]) for a in art]
        lines.append("")
        lines.append(AFFILIATE_TAIL)
        return {"ok": True, "text": "\n".join(lines), "reason": "", "article": art[0] if art else None}

    # links=false: the matching article of ours is the comment. A topic-specific
    # entry from offers.json wins; the channel-wide default does not, because a
    # generic guide on every video is not "the article matching the topic" and
    # would paper over a missing match. No match, no comment: retry instead.
    topic_art = [a for a in art if a.get("topic_specific")]
    hit = topic_art[0] if topic_art else match_article(topic_title, load_catalog())
    if not hit:
        reason = ("no article of ours on the three approved sites matches this topic "
                  "(topic: %r); no link invented, slot kept in retry" % (topic_title or ""))
        return {"ok": False, "text": None, "reason": reason, "article": None}
    text = "Related article: %s - %s\n\n%s" % (hit["title"], hit["url"], RELATED_TAIL)
    return {"ok": True, "text": text, "reason": "", "article": hit}


def _topic_meta(topic_id):
    """(title, links) for a topic id, straight from content/topics.json."""
    try:
        data = json.loads((ROOT / "content" / "topics.json").read_text())
        for t in data.get("topics", []):
            if str(t.get("id")) == str(topic_id):
                return t.get("title", ""), bool(t.get("links"))
    except Exception:
        pass
    return "", False


def build(topic_id=None, video_id=None):
    """Entry point used by make_video.py: the comment text, or None for a retry.

    With a video_id the caller is mid-run: older queued comments are retried
    first (best effort), and a topic that has no matching article of ours is
    queued in content/comment_retry.json with its reason instead of being given
    a guessed link or a bare disclosure-only comment.
    """
    title, links = _topic_meta(topic_id)
    if video_id:
        try:
            retry_queued()
        except SystemExit:
            pass
        except Exception as e:
            _log("comment_links: queued retry skipped (%s)" % str(e)[:120])
    res = build_comment(title, topic_id, links=links)
    if res["ok"]:
        return res["text"]
    _log("COMMENT RETRY: %s" % res["reason"])
    if video_id:
        queue_retry(video_id, topic_id, title, res["reason"])
    return None


# ------------------------------------------------------------------ retry queue
def _retry_load():
    if not RETRY.is_file():
        return []
    try:
        return json.loads(RETRY.read_text())
    except Exception:
        return []


def _retry_save(items):
    RETRY.parent.mkdir(parents=True, exist_ok=True)
    RETRY.write_text(json.dumps(items, indent=1, ensure_ascii=False))


def queue_retry(video_id, topic_id, title, reason):
    items = [i for i in _retry_load() if i.get("video_id") != video_id]
    items.append({"video_id": video_id, "topic_id": topic_id, "title": title,
                  "reason": reason, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    _retry_save(items)
    _log("COMMENT RETRY queued for %s: %s" % (video_id, reason))
    return items


def clear_retry(video_id):
    items = [i for i in _retry_load() if i.get("video_id") != video_id]
    _retry_save(items)


# --------------------------------------------------------------- YouTube calls
def _call(url, data=None, headers=None):
    body = None
    if data is not None:
        body = data if isinstance(data, bytes) else urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=body, headers=dict(headers or {}))
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read().decode() or "{}"
    return json.loads(raw)


def _token():
    cid, sec, rt = (os.environ.get(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))
    if not (cid and sec and rt):
        sys.exit("missing YouTube credentials")
    return _call("https://oauth2.googleapis.com/token",
                 {"client_id": cid, "client_secret": sec, "refresh_token": rt,
                  "grant_type": "refresh_token"},
                 {"Content-Type": "application/x-www-form-urlencoded"})["access_token"]


def _existing(tok, vid):
    url = ("https://www.googleapis.com/youtube/v3/commentThreads?part=snippet"
           "&videoId=%s&maxResults=100" % vid)
    try:
        d = _call(url, headers={"Authorization": "Bearer " + tok})
    except Exception as e:
        _log("warn: cannot list comments for %s %s" % (vid, str(e)[:120]))
        return None
    out = []
    for it in d.get("items", []):
        s = it["snippet"]["topLevelComment"]["snippet"]
        out.append(s.get("textOriginal") or s.get("textDisplay") or "")
    return out


def _post_comment(tok, vid, text):
    return _call("https://www.googleapis.com/youtube/v3/commentThreads?part=snippet",
                 json.dumps({"snippet": {"videoId": vid,
                                         "topLevelComment": {"snippet": {"textOriginal": text}}}}).encode(),
                 {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})


def retry_queued(tok=None, topic_lookup=None):
    """Re-try every queued comment; drop an entry once its comment is posted."""
    items = _retry_load()
    if not items:
        return 0
    tok = tok or _token()
    rc = 0
    for it in items:
        title = it.get("title") or ""
        if topic_lookup:
            title = topic_lookup(it.get("topic_id"), title) or title
        res = build_comment(title, it.get("topic_id"), links=False)
        if not res["ok"]:
            _log("retry still waiting %s: %s" % (it.get("video_id"), res["reason"]))
            continue
        try:
            have = _existing(tok, it["video_id"])
            if have is None:
                _log("retry skipped %s (cannot verify existing comments)" % it["video_id"])
                rc = 1
                continue
            link = [ln for ln in res["text"].splitlines() if "http" in ln][0].split()[-1]
            if any(link in (t or "") for t in have):
                _log("retry: %s already carries the link" % it["video_id"])
                clear_retry(it["video_id"])
                continue
            _post_comment(tok, it["video_id"], res["text"])
            _log("retry posted %s" % it["video_id"])
            clear_retry(it["video_id"])
        except Exception as e:
            _log("retry FAILED %s %s" % (it["video_id"], str(e)[:200]))
            rc = 1
    return rc


def backfill():
    ids = [x for x in os.environ.get("VIDEO_IDS", "").replace(",", " ").split() if x]
    if not ids:
        sys.exit("no VIDEO_IDS")
    res = build_comment(os.environ.get("TOPIC_TITLE", ""), os.environ.get("TOPIC_ID"), links=True)
    text = res["text"]
    if not text:
        sys.exit("no comment can be built (%s) - refusing to post" % res["reason"])
    link = [ln for ln in text.splitlines() if "http" in ln][0].split()[-1]
    tok = _token()
    rc = 0
    for vid in ids:
        have = _existing(tok, vid)
        if have is None:
            _log("skip %s (cannot verify existing comments)" % vid); rc = 1; continue
        if any(link in (t or "") for t in have):
            _log("skip %s (already carries the link)" % vid); continue
        try:
            _post_comment(tok, vid, text)
                      # public-visibility gate: a held or filtered comment is not a posted comment
            import time as _t
            _seen = None
            for _ in range(4):
                _t.sleep(15)
                _seen = _existing(tok, vid)
                if _seen and text in _seen:
                    break
            if _seen is None:
                _log("::warning::cannot verify public visibility on %s (list call failed)" % vid)
            elif text not in _seen:
                _log("::error::comment on %s is not publicly visible after 60s - held or filtered by YouTube" % vid)
                sys.exit(1)
            _log("posted %s" % vid)
        except Exception as e:
            _log("FAILED %s %s" % (vid, str(e)[:200])); rc = 1
    return rc


def _arg(flag, default=None):
    if flag in sys.argv:
        i = sys.argv.index(flag)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


if __name__ == "__main__":
    if "--retry" in sys.argv:
        raise SystemExit(retry_queued())
    if "--backfill" in sys.argv:
        raise SystemExit(backfill())
    title = _arg("--title", "")
    topic_id = _arg("--topic-id")
    links = _arg("--links", "false").lower() in ("1", "true", "yes")
    res = build_comment(title, topic_id, links=links)
    if res["ok"]:
        print(res["text"])
    else:
        print("COMMENT RETRY: %s" % res["reason"])
        raise SystemExit(3)
