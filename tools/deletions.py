"""Remove episodes and podcasts their owners deleted, without losing ones that
only rolled off a feed that lists recent episodes.

Rules (one daily run at a time; state lives in deletions_state.json):
1. Deletions are only judged after a successful full read of the feed: no
   error and at least one audio episode. Never on an error or an empty feed.
2. Missing from the feed while OLDER episodes are still listed: probably
   deleted. Once it is missing on 3 daily runs in a row, its audio link is
   checked: removed only if the audio is gone (404/410). If it still plays it
   is kept (some feeds rotate episodes in and out) and rechecked weekly.
3. Missing and everything older is missing too (rolled off the end): kept,
   but its audio link is checked a few at a time. Removed after 3 checks on
   different days that all answer 404 or 410. Timeouts, blocks (401/403/429)
   and server errors never count, and any good answer resets the count.
4. Host moves: when IDs change but the title and date match (within a day),
   the episode keeps its old ID, so favorites and shared links still work.
   Never counted as a deletion.
5. A podcast whose feed answers 404 or 410 on 14 different days in a row is
   hidden (marked "hidden", nothing erased) and reported.
6. do_not_list.json is permanent and overrides everything: the feed, the
   saved archive and backfill.
7. Safety stop: if a run would remove more than 10% of a podcast's episodes,
   or more than 1% of all episodes, nothing is removed and the run stops for
   a person to approve (--approve-large). The do-not-list is not counted.
"""
import json, re, urllib.error, urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = ROOT / "deletions_state.json"
DNL_FILE = ROOT / "do_not_list.json"
MISSING_RUNS = 3          # rule 2
DEAD_AUDIO_CHECKS = 3     # rule 3
FEED_DEAD_DAYS = 14       # rule 5
AUDIO_BUDGET = 400        # audio links checked per run (rule 3, "gradually")
SHOW_LIMIT = 0.10         # rule 7
TOTAL_LIMIT = 0.01
UA = {"User-Agent": "Mozilla/5.0 (KosherAudio/1.0; +https://mg85-code.github.io/kosher-audio/)"}


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def load_state():
    s = load(STATE_FILE, {})
    for k in ("missing", "audio", "feed_dead"):
        s.setdefault(k, {})
    s.setdefault("hidden", [])
    return s


def load_dnl():
    d = load(DNL_FILE, {})
    return {"shows": set(d.get("shows", [])), "episodes": set(d.get("episodes", []))}


def norm_title(t):
    return re.sub(r"[^\w]+", " ", (t or "").lower(), flags=re.UNICODE).strip()


def near(d1, d2, days=1):
    try:
        a, b = date.fromisoformat(d1[:10]), date.fromisoformat(d2[:10])
        return abs((a - b).days) <= days
    except Exception:
        return False


def remap_moved(fresh, known):
    """Rule 4. Give fresh episodes whose ID changed (host move) their old ID.
    Returns (fresh_remapped, {old_id: new_id})."""
    fresh_ids = {ep["id"] for ep in fresh}
    by_title = {}
    for ep in known:
        if ep["id"] not in fresh_ids:
            by_title.setdefault(norm_title(ep.get("title")), []).append(ep)
    out, moved = [], {}
    for ep in fresh:
        cands = by_title.get(norm_title(ep.get("title"))) or []
        match = next((k for k in cands if k["id"] not in moved and near(k.get("date", ""), ep.get("date", ""))), None)
        if match and norm_title(ep.get("title")):
            moved[match["id"]] = ep["id"]
            ep = dict(ep, id=match["id"])
        out.append(ep)
    return out, moved


def feed_status(err):
    """HTTP status of a failed feed read, or None."""
    return getattr(err, "code", None)


def check_audio(url, timeout=15):
    """'dead' for 404/410, 'ok' for a good answer, None for anything unclear."""
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, headers=dict(UA, Range="bytes=0-0"), method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return "ok" if r.status < 400 else None
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return "dead"
            if e.code in (405, 501) and method == "HEAD":
                continue  # host doesn't allow HEAD; try a tiny GET
            return None   # 401/403/429/5xx: blocked or busy, never counts
        except Exception:
            return None   # timeout, DNS, TLS: never counts
    return None


class Planner:
    """Works out, for every podcast, which episodes go this run. Writes nothing."""

    def __init__(self, today=None):
        self.today = today or date.today().isoformat()
        self.state = load_state()
        self.dnl = load_dnl()
        self.gone = {}          # show_id -> set of ids removed this run (rules 2, 3)
        self.dnl_gone = {}      # show_id -> set removed by the do-not-list
        self.moved = {}         # show_id -> {old: new}
        self.pending = {}       # show_id -> [(id, title, date, runs_missing)] not yet removed
        self.rolled = []        # (show_id, ep) candidates for audio checks
        self.newly_hidden = []  # (show_id, title)
        self.titles = {}
        self.sizes, self.total = {}, 0
        self.preview = False    # test run: check the audio of every middle-missing episode now
        self.due_mid = []       # missing from the middle long enough; audio decides
        self.kept_playing = []
        self.mid_result = {"ok": 0, "dead": 0, "unclear": 0}

    # ---- rule 6 -------------------------------------------------------
    def strip_dnl(self, show_id, eps):
        out = [ep for ep in eps if ep["id"] not in self.dnl["episodes"]]
        if len(out) != len(eps):
            self.dnl_gone.setdefault(show_id, set()).update(ep["id"] for ep in eps if ep["id"] in self.dnl["episodes"])
        return out

    # ---- rule 5 -------------------------------------------------------
    def feed_result(self, show_id, title, ok, err):
        fd = self.state["feed_dead"]
        code = feed_status(err)
        if ok:
            fd.pop(show_id, None)
            if show_id in self.state["hidden"]:
                self.state["hidden"].remove(show_id)
            return
        if code in (404, 410):
            rec = fd.setdefault(show_id, {"first": self.today, "days": 0, "last": ""})
            if rec["last"] != self.today:
                # a day without a 404 (other error) does not break the run of days
                rec["days"] += 1
                rec["last"] = self.today
            if rec["days"] >= FEED_DEAD_DAYS and show_id not in self.state["hidden"]:
                self.state["hidden"].append(show_id)
                self.newly_hidden.append((show_id, title))

    def is_hidden(self, show_id):
        return show_id in self.state["hidden"]

    # ---- rules 1-4 ----------------------------------------------------
    def plan_show(self, show_id, title, fresh, known, full_read):
        """fresh: episodes just read from the feed (already do-not-list filtered).
        known: everything saved before (shelf + archive). Returns remapped fresh."""
        self.titles[show_id] = title
        if not full_read or not fresh:
            return fresh  # rule 1: no judgement on errors or empty feeds
        fresh, moved = remap_moved(fresh, known)
        if moved:
            self.moved[show_id] = moved
        ids = {ep["id"] for ep in fresh}
        dated = [ep["date"] for ep in fresh if ep.get("date")]
        oldest = min(dated) if dated else ""
        miss = self.state["missing"]
        gone = set()
        for ep in known:
            eid = ep["id"]
            if eid in ids:
                miss.pop(eid, None)
                self.state["audio"].pop(eid, None)
                continue
            if oldest and ep.get("date") and ep["date"] > oldest:
                rec = miss.setdefault(eid, {"n": 0, "last": ""})
                if rec["last"] != self.today:
                    rec["n"] += 1
                    rec["last"] = self.today
                recent_ok = rec.get("plays") and (date.fromisoformat(self.today) - date.fromisoformat(rec["plays"])).days < 7
                if (rec["n"] >= MISSING_RUNS or self.preview) and ep.get("audio") and not recent_ok:
                    # Missing long enough: remove only if its audio is gone too (checked below).
                    self.due_mid.append((show_id, ep))
                elif rec["n"] >= MISSING_RUNS and not ep.get("audio"):
                    gone.add(eid)
                else:
                    self.pending.setdefault(show_id, []).append((eid, ep.get("title", ""), ep.get("date", ""), rec["n"]))
            else:
                miss.pop(eid, None)
                if ep.get("audio"):
                    self.rolled.append((show_id, ep))
        if gone:
            self.gone[show_id] = gone
        return fresh

    # ---- rule 3 -------------------------------------------------------
    def check_missing(self, checker=check_audio):
        """Episodes missing from the middle of their feed long enough: remove only
        when the audio link is gone (404/410). Still plays: keep it (rechecked weekly).
        Unclear (timeout, block): wait for the next run."""
        from concurrent.futures import ThreadPoolExecutor
        miss = self.state["missing"]
        with ThreadPoolExecutor(max_workers=8) as ex:
            answers = list(ex.map(lambda x: checker(x[1]["audio"]), self.due_mid))
        for (show_id, ep), ans in zip(self.due_mid, answers):
            rec = miss.get(ep["id"], {})
            if ans == "dead":
                self.mid_result["dead"] += 1
                self.gone.setdefault(show_id, set()).add(ep["id"])
            elif ans == "ok":
                self.mid_result["ok"] += 1
                rec["plays"] = self.today
                self.kept_playing.append((show_id, ep))
            else:
                self.mid_result["unclear"] += 1
                self.pending.setdefault(show_id, []).append((ep["id"], ep.get("title", ""), ep.get("date", ""), rec.get("n", 1)))

    def run_audio_checks(self, budget=AUDIO_BUDGET, checker=check_audio):
        self.check_missing(checker)
        audio = self.state["audio"]
        # least recently checked first, so every link gets its turn
        self.rolled.sort(key=lambda x: audio.get(x[1]["id"], {}).get("checked", ""))
        results = {"ok": 0, "dead": 0, "unclear": 0}
        from concurrent.futures import ThreadPoolExecutor
        batch = [x for x in self.rolled if audio.get(x[1]["id"], {}).get("checked") != self.today][:budget]
        with ThreadPoolExecutor(max_workers=8) as ex:
            answers = list(ex.map(lambda x: checker(x[1]["audio"]), batch))
        for (show_id, ep), ans in zip(batch, answers):
            rec = audio.setdefault(ep["id"], {"n": 0, "checked": ""})
            rec["checked"] = self.today
            if ans == "dead":
                rec["n"] += 1
                results["dead"] += 1
                if rec["n"] >= DEAD_AUDIO_CHECKS:
                    self.gone.setdefault(show_id, set()).add(ep["id"])
                else:
                    self.pending.setdefault(show_id, []).append((ep["id"], ep.get("title", ""), ep.get("date", ""), -rec["n"]))
            elif ans == "ok":
                rec["n"] = 0
                results["ok"] += 1
            else:
                results["unclear"] += 1
        return results, len(batch)

    # ---- rule 7 -------------------------------------------------------
    def safety(self, sizes, total):
        """sizes: show_id -> number of episodes known. Returns list of problems."""
        self.sizes, self.total = sizes, total
        problems = []
        removed = sum(len(v) for v in self.gone.values())
        for sid, ids in self.gone.items():
            n = sizes.get(sid, 0)
            if n and len(ids) / n > SHOW_LIMIT:
                problems.append(f"{self.titles.get(sid, sid)}: {len(ids)} of {n} episodes ({len(ids) / n:.0%})")
        if total and removed / total > TOTAL_LIMIT:
            problems.append(f"All podcasts: {removed} of {total} episodes ({removed / total:.1%})")
        return problems

    def save_state(self):
        STATE_FILE.write_text(json.dumps(self.state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # ---- report -------------------------------------------------------
    def report(self, all_eps, dry, audio_summary=None, problems=()):
        L = []
        head = "Test run (nothing changed)" if dry else "Daily run"
        L.append(f"# Deleted episodes: {head}, {self.today}")
        removed = [(sid, eid) for sid, ids in self.gone.items() for eid in ids]
        dnl = [(sid, eid) for sid, ids in self.dnl_gone.items() for eid in ids]
        pend_mid = [(sid, x) for sid, xs in self.pending.items() for x in xs if x[3] > 0]
        pend_dead = [(sid, x) for sid, xs in self.pending.items() for x in xs if x[3] < 0]
        L.append("")
        L.append(f"- Removed this run: **{len(removed)}**")
        mr = self.mid_result
        if sum(mr.values()):
            L.append(f"- Missing from the middle of their feed, audio checked: **{mr['dead']} gone** (removed), **{mr['ok']} still play** (kept), {mr['unclear']} unclear (wait)")
        L.append(f"- Missing from the middle, waiting for {MISSING_RUNS} runs in a row (then the audio decides): **{len(pend_mid)}**")
        L.append(f"- Old episodes whose audio answered 404/410, removed after {DEAD_AUDIO_CHECKS} checks: **{len(pend_dead)}** waiting")
        if audio_summary:
            (res, n) = audio_summary
            L.append(f"- Audio links checked this run: {n} (good {res['ok']}, gone {res['dead']}, unclear {res['unclear']}); {len(self.rolled)} old episodes are in the rotation")
        L.append(f"- Kept because the podcast moved hosts (matched by title and date): **{sum(len(v) for v in self.moved.values())}**")
        L.append(f"- Removed by the do-not-list: **{len(dnl)}** episodes, {len(self.dnl['shows'])} podcasts")
        dead_feeds = {k: v for k, v in self.state["feed_dead"].items()}
        L.append(f"- Podcasts whose feed answers 404/410: {len(dead_feeds)} (hidden after {FEED_DEAD_DAYS} days); newly hidden: {len(self.newly_hidden)}")
        if problems:
            L += ["", "## Safety stop: nothing was removed", ""] + [f"- {p}" for p in problems]
        # What the safety stop will say once the waiting ones are due
        proj = {}
        for sid, ids in self.gone.items():
            proj.setdefault(sid, set()).update(ids)
        for sid, xs in self.pending.items():
            proj.setdefault(sid, set()).update(x[0] for x in xs)
        big = []
        for sid, ids in proj.items():
            n = self.sizes.get(sid, 0)
            if n and len(ids) / n > SHOW_LIMIT:
                big.append((len(ids) / n, f"{self.titles.get(sid, sid)}: {len(ids)} of {n} ({len(ids) / n:.0%})"))
        tot = sum(len(v) for v in proj.values())
        L.append(f"- If all the waiting ones are removed: {tot} of {self.total} episodes ({(tot / self.total if self.total else 0):.2%}); podcasts over the 10% limit: {len(big)}")
        if big:
            L += ["", "## Would hit the 10% safety stop (largest first, up to 20)", ""] + [f"- {t}" for _, t in sorted(big, reverse=True)[:20]]
        ex = removed + [(sid, x[0]) for sid, x in pend_mid] + [(sid, x[0]) for sid, x in pend_dead]
        if ex:
            L += ["", "## Examples (up to 20)", ""]
            for sid, eid in ex[:20]:
                ep = all_eps.get(eid, {})
                L.append(f"- **{self.titles.get(sid) or sid}**: {ep.get('title', eid)} ({ep.get('date', '')})")
        if self.newly_hidden:
            L += ["", "## Podcasts hidden (feed gone 14 days)", ""] + [f"- {t} (`{s}`)" for s, t in self.newly_hidden]
        moved_ex = [(sid, o, n) for sid, m in self.moved.items() for o, n in m.items()][:10]
        if moved_ex:
            L += ["", "## Host moves kept (examples)", ""] + [f"- {self.titles.get(s, s)}: {all_eps.get(o, {}).get('title', o)}" for s, o, n in moved_ex]
        return "\n".join(L) + "\n"
