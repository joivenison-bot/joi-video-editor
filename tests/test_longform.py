"""Fast checks for the long-video code: python -m pytest -q tests/test_longform.py  (no network, no speech model)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import clip_podcast as cp  # noqa: E402
import edit_longform as el  # noqa: E402
import longform as lf  # noqa: E402
import speaker  # noqa: E402

PROF = lf.load_profile("joi")


def talk(n=40, per=12, wlen=0.3, gap=0.05, pause=0.4):
    """n sentences of per words each."""
    words, t = [], 1.0
    for i in range(n):
        for k in range(per):
            words.append({"w": f"word{i}x{k}" + ("." if k == per - 1 else ""), "s": round(t, 3), "e": round(t + wlen, 3), "p": 0.9})
            t += wlen + gap
        t += pause
    return {"mode": "whisper", "model": "test", "duration": t + 2, "words": words, "sentences": lf.sentences(words)}


def clip(a, b, **k):
    return {"from": a, "to": b, "title": "T", "hookText": f"YOUR LLC IS NOT ENOUGH {a} 🚫", "keyword": "BANK",
            "caption": 'Read this‼️\n.\nComment "BANK"⤵️⤵️', **k}


def test_sentences_cover_every_word_once():
    tr = talk()
    assert len(tr["sentences"]) == 40 and all(s["end"] for s in tr["sentences"])
    assert [k for s in tr["sentences"] for k in range(s["w0"], s["w1"] + 1)] == list(range(len(tr["words"])))
    w = [{"w": x, "s": i, "e": i + .5} for i, x in enumerate("Ask Dr. Smith today.".split())]
    assert len(lf.sentences(w)) == 1


def test_good_clips_pass_and_bad_ones_are_named():
    tr = talk()
    assert cp.check({"clips": [clip(0, 6), clip(10, 17)]}, tr, PROF)["ok"]
    cases = [(clip(0, 1), "must be 20-60"), (clip(0, 39), "must be 20-60"), (clip(5, 99), "sentence numbers"),
             (clip("0", 6), "sentence numbers"), (clip(0, 6, hookText="a b c d e f g h i j"), "hookText has 10"),
             (clip(0, 6, caption="no cta"), "exactly one Comment"), (clip(0, 6, keyword="MONEY"), "keyword"),
             (clip(0, 6, caption='Make $5,000 a week! Comment "BANK"'), "money promise"),
             (clip(0, 6, caption='Comment "BANK" or comment "LLC"'), "exactly one")]
    for c, msg in cases:
        rep = cp.check({"clips": [c]}, tr, PROF)
        assert not rep["ok"] and any(msg in e for e in rep["clips"][0]["errors"]), (msg, rep)
    assert any("overlaps clip 1" in e for e in cp.check({"clips": [clip(0, 6), clip(6, 12)]}, tr, PROF)["clips"][1]["errors"])
    assert not cp.check({"clips": [clip(i * 6, i * 6 + 5) for i in range(6)]}, tr, PROF)["ok"]


def test_clip_must_end_and_start_on_a_full_sentence():
    tr = talk()
    tr["sentences"][6]["end"] = False
    assert "stop mid-thought" in str(cp.check({"clips": [clip(0, 6)]}, tr, PROF))
    tr["sentences"][7]["s"] = tr["sentences"][6]["e"] + 0.1
    assert "middle of a sentence" in str(cp.check({"clips": [clip(7, 13)]}, tr, PROF))


def test_window_never_reaches_neighbour_words():
    for pause in (0.0, 0.1, 0.4, 3.0):
        tr = talk(pause=pause)
        for c in (clip(0, 6), clip(5, 11), clip(33, 39)):
            a, b = cp.window(tr, c)
            S, W = tr["sentences"], tr["words"]
            w0, w1 = S[c["from"]]["w0"], S[c["to"]]["w1"]
            assert 0 <= a <= W[w0]["s"] and W[w1]["e"] <= b <= tr["duration"]
            assert w0 == 0 or a >= W[w0 - 1]["e"] - 1e-3
            assert w1 + 1 == len(W) or b <= W[w1 + 1]["s"] + 1e-3


def ws(text, t=0.0, step=.5):
    return [{"w": w, "s": t + i * step, "e": t + i * step + .4} for i, w in enumerate(text.split())]


def test_second_listen_improves_words_but_never_loses_one():
    want = ws("your LLC is not enough today", 1.0)
    heard = ws("so your llc, is not enough, today. And then", .5)
    got, share = cp.realign(heard, want)
    assert [w["w"] for w in got] == ["your", "llc,", "is", "not", "enough,", "today."] and share == 1
    # a whole sentence missed by the second listen stays (it used to be cut out of the reel)
    want = ws("ask not what you can do. ask what we can do. ask not what you can do.")
    for lost in (slice(0, 6), slice(6, 11), slice(11, 17)):
        heard = [w for i, w in enumerate(want) if i not in range(*lost.indices(17))]
        got, share = cp.realign(heard, want)
        assert [w["w"] for w in got] == [w["w"] for w in want] and share < .75
    assert [w["w"] for w in cp.realign([], want)[0]] == [w["w"] for w in want]
    got, _ = cp.realign(ws("the bankable number"), ws("the bank bull number"))
    assert [w["w"] for w in got] == ["the", "bankable", "number"] or len(got) == 4
    assert all(x["s"] < y["s"] and x["e"] <= y["s"] for x, y in zip(got, got[1:]))


def test_drive_ids_are_checked_and_a_web_page_is_not_a_video(tmp_path, monkeypatch):
    import requests
    for bad in ("", "abc", "../../x12345678", "abc&id=zzzzzzzzzz", "https://evil.com/aaaaaaa"):
        with pytest.raises(lf.UserError):
            lf.drive_url(bad)
    assert lf.drive_url("1AbC_def-12345").startswith("https://drive.usercontent.google.com/download?id=1AbC_def-12345&")

    class Page:
        status_code, headers = 200, {"Content-Type": "text/html; charset=utf-8"}
        __enter__ = lambda self: self
        __exit__ = lambda self, *a: None
    monkeypatch.setattr(requests, "get", lambda u, **k: Page())
    with pytest.raises(lf.UserError, match="Anyone with the link"):
        lf.pull(lf.drive_url("1AbC_def-12345"), tmp_path / "x.mp4", 10, 5, lf.Log())


def test_download_only_from_known_hosts(tmp_path):
    for u in ("http://files.leadconnectorhq.com/x.mp4", "https://evil.com/x.mp4", "https://files.leadconnectorhq.com.evil.com/x",
              "https://files.leadconnectorhq.com@evil.com/x", "file:///etc/passwd"):
        with pytest.raises(lf.UserError):
            lf.pull(u, tmp_path / "x.mp4", 10, 5, lf.Log())


def test_find_files_reads_only_the_right_folder():
    def get(path, q):
        if q["type"] == "folder":
            return {"files": [{"_id": "A", "name": "Long videos", "parentId": ""}] if not q.get("parentId") else
                    [{"_id": "P", "name": "podcast", "parentId": "A"}, {"_id": "Y", "name": "YouTube", "parentId": "A"}]}
        assert q["parentId"] == "P"
        mk = lambda i, **k: {"_id": i, "name": i + ".mp4", "contentType": "video/mp4", "parentId": "P", "size": 5, "url": "u", **k}
        return {"files": [mk("ok"), mk("gone", deleted=True), mk("busy", pendingUpload=True), mk("other", parentId=""),
                          mk("pic", name="a.png", contentType="image/png")]}
    assert [f["id"] for f in lf.find_files(PROF, "podcast", get)] == ["ok"]
    with pytest.raises(lf.UserError):
        lf.find_files(PROF, "podcast", lambda p, q: {"files": []})


def test_chunk_borders_fall_in_silence():
    x = np.random.default_rng(1).normal(0, .1, 900 * lf.SR).astype(np.float32)
    for t in (295, 601):
        x[int(t * lf.SR):int((t + .6) * lf.SR)] = 0
    b = lf.chunk_borders(x, 300)
    assert b[0][0] == 0 and abs(b[-1][1] - 900) < .01 and all(p[1] == q[0] for p, q in zip(b, b[1:]))
    assert 295 <= b[0][1] <= 295.6


def test_speaker_choice_follows_the_moving_mouth_and_does_not_flicker():
    n = 100
    a, b = np.zeros(n), np.zeros(n)
    a[:50], b[:50], a[50:], b[50:] = .6, .1, .1, .6
    p = speaker.choose([{"talk": a}, {"talk": b}], n)
    assert len(p) == n and p[0] == 0 and p[-1] == 1 and sum(x != y for x, y in zip(p, p[1:])) == 1 and 45 <= p.index(1) <= 60
    z = np.tile([.6, .6, .1, .1], 25)
    assert sum(x != y for x, y in zip(*(lambda q: (q, q[1:]))(speaker.choose([{"talk": z}, {"talk": .7 - z}], n)))) <= 2


def test_camera_cuts_are_found_but_movement_is_not():
    r = np.random.default_rng(2)
    d = r.uniform(0.5, 2.5, 300); d[[40, 200]] = 14, 30
    assert speaker.cut_frames(list(d)) == [40, 200]
    assert speaker.cut_frames(list(r.uniform(6, 12, 300))) == []        # a moving camera


# ---- YouTube
def yplan(tr, drops=(), sil=()):
    return el.plan(tr, set(drops), [list(s) for s in sil], PROF["youtube"])


def test_only_real_silence_is_cut():
    tr = talk(n=10)
    for w in tr["words"][60:]:
        w["s"] += 5; w["e"] += 5
    tr["duration"] += 5
    tr["sentences"] = lf.sentences(tr["words"])
    a, b = tr["words"][59]["e"], tr["words"][60]["s"]
    voice_kept, cut_ = yplan(tr), yplan(tr, sil=[(a, b)])          # first: voice the model did not write down
    assert len(voice_kept["segments"]) == 1
    assert voice_kept["out_duration"] - cut_["out_duration"] == pytest.approx(b - a - .5, abs=.1)
    assert len(cut_["words"]) == len(tr["words"])
    short = yplan(tr, sil=[(tr["words"][11]["e"], tr["words"][12]["s"])])
    assert short["out_duration"] == voice_kept["out_duration"]


def test_fillers_and_dropped_sentences_go_and_words_stay_in_order():
    tr = talk(n=12)
    tr["words"][30]["w"] = "um"
    p = yplan(tr, drops=[4, 5])
    ks = [w["k"] for w in p["words"]]
    assert 30 not in ks and not set(range(48, 72)) & set(ks) and len(ks) == 144 - 1 - 24 and ks == sorted(ks)
    ws = p["words"]
    assert all(x["s"] < x["e"] <= p["out_duration"] + .01 for x in ws) and all(x["s"] <= y["s"] for x, y in zip(ws, ws[1:]))


def test_parts_keep_every_frame_and_audio_matches():
    segs = [(0.0, 3.0), (4.0, 140.0), (141.5, 142.1), (150.0, 300.5)]
    parts = el.parts_of(segs)
    n = el.frames(segs)
    assert sum(el.frames(p) for p in parts) == n and len(parts) >= 4
    assert len(el.cut_audio(np.zeros((301 * el.SR, 2), np.int16), segs)) == n * el.SR // el.FPS


def meta(**k):
    return {"title": "How to set up your LLC the right way", "description": "x" * 80, "tags": ["LLC"], "thumbText": "SET UP RIGHT",
            "chapters": [{"sentence": 0, "title": "Start"}, {"sentence": 10, "title": "Two"}, {"sentence": 20, "title": "Three"}], **k}


def test_meta_rules():
    tr = talk()
    assert el.check_meta(meta(), tr) == []
    for bad in (meta(title="x" * 71), meta(thumbText="one two three four five six"), meta(chapters=[]), meta(drop=[[0, 30]]),
                meta(drop=[[10, 11]]), meta(drop="x"), meta(title="Make $9000 a week"), meta(description="a <b> " + "x" * 80)):
        assert el.check_meta(bad, tr), bad


def test_chapters_follow_youtube_rules_and_srt_is_clean():
    tr = talk()
    p = yplan(tr)
    c = el.chapters(meta(), tr, p["words"], 3.0, p["out_duration"] + 7)
    assert c[0]["t"] == 0 and len(c) == 3 and all(y["t"] - x["t"] >= 10 for x, y in zip(c, c[1:]))
    s = el.srt(p["words"], 3.0, PROF)
    cues = [b.split("\n") for b in s.strip().split("\n\n")]
    times = [tuple(sum(float(v) * m for v, m in zip(t.replace(",", ".").split(":"), (3600, 60, 1))) for t in q[1].split(" --> ")) for q in cues]
    assert all(a < b for a, b in times) and all(x[1] <= y[0] + 1e-6 for x, y in zip(times, times[1:]))
    assert all(len(q) <= 4 for q in cues) and times[0][0] >= 3
    assert lf.fix_text("my llc's and an ein", PROF) == "my LLCs and an EIN"


def test_every_profile_is_complete():
    base = set(PROF)
    for f in (lf.ROOT / "profiles").glob("*.json"):
        assert set(json.loads(f.read_text())) >= base, f.name


# ---- network code against a local stand-in server
@pytest.fixture
def server():
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    blob = bytes(np.random.default_rng(3).integers(0, 256, 5_000_000, np.uint8))
    got = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            r = self.headers.get("Range")
            a = int(r[6:-1]) if r else 0
            got.append(a)
            self.send_response(206 if r else 200)
            self.send_header("Content-Length", str(len(blob) - a))
            self.end_headers()
            self.wfile.write(blob[a:])

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            got.append((self.headers["Content-Type"], body))
            out = b'{"url": "https://files.example/x", "fileId": "f1"}'
            self.send_response(201)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", blob, got
    srv.shutdown()


def test_download_resumes_and_checks_the_size(server, tmp_path, monkeypatch):
    import requests
    url, blob, got = server
    real = requests.get
    monkeypatch.setattr(requests, "get", lambda u, **k: real(url, **k))
    u, dst = "https://files.leadconnectorhq.com/v.mp4", tmp_path / "ep" / "raw.mp4"
    assert lf.pull(u, dst, len(blob), -1, lf.Log()) is False and not dst.exists()      # no time left: stops, keeps the part
    assert lf.pull(u, dst, len(blob), 60, lf.Log()) is True
    assert dst.read_bytes() == blob and got[0] == 0 and got[1] > 0
    assert lf.pull(u, dst, len(blob), 60, lf.Log()) is True and len(got) == 2          # already there: no new download
    with pytest.raises(RuntimeError, match="incomplete"):
        lf.pull(u, tmp_path / "b.mp4", len(blob) + 5, 60, lf.Log())


def test_upload_sends_the_whole_file_as_a_form(server, tmp_path, monkeypatch):
    import email

    import ghl_upload
    url, blob, got = server
    monkeypatch.setattr(ghl_upload, "BASE", url)
    (tmp_path / "youtube.mp4").write_bytes(blob)
    out = lf.deliver([tmp_path / "youtube.mp4"], "ep1")
    ctype, body = got[0]
    m = email.message_from_bytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + body)
    parts = {p.get_param("name", header="content-disposition"): p for p in m.get_payload()}
    assert parts["name"].get_payload(decode=True).strip() == b"ep1-youtube.mp4"
    assert parts["file"].get_filename() == "ep1-youtube.mp4" and blob in body
    assert out["youtube.mp4"]["fileId"] == "f1"
    (tmp_path / "big.srt").write_bytes(b"0" * 25_000_001)
    with pytest.raises(RuntimeError, match="25 MB"):
        lf.deliver([tmp_path / "big.srt"], "ep1")


def test_public_card_never_contains_the_drive_file_id():
    import clip_podcast as cp
    c = {"start": 1.0, "end": 30.0, "title": "T", "hookText": "H", "caption": "C", "keyword": "BANK"}
    ep = {"id": "1AbCdEfGhIjKlMnOpQrStUv", "name": "Episode 1.mp4"}
    a, b = (cp.job_for(c, 1, ep, lf.load_profile("joi")) for _ in range(2))
    assert ep["id"] not in str(a) and a["videoId"] == b["videoId"]            # same episode = same card on a rerun
    assert a["videoId"] != cp.job_for(c, 1, {"id": "another_file_id"}, lf.load_profile("joi"))["videoId"]
    assert a["source"] == "podcast" and a["postMode"] == "draft"
