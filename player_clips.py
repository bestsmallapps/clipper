"""Find one player by jersey number (OCR) and/or name (speech) and cut a reel.
CLI:  python player_clips.py game.mp4 --number 3 --name Davis
Also used by app.py (the web app)."""
import argparse, os, re, subprocess, tempfile


def audio_hits(video, name, model_size, log=print):
    from faster_whisper import WhisperModel
    log(f"Listening for '{name}' (model: {model_size})...")
    model = WhisperModel(model_size, compute_type="int8")
    segments, _ = model.transcribe(video, word_timestamps=True, vad_filter=True)
    key = re.sub(r"[^a-z0-9]", "", name.lower())
    times = []
    for seg in segments:
        log(f"Listening... {int(seg.end // 60)} min processed, name heard {len(times)} times")
        for w in seg.words or []:
            if key and key in re.sub(r"[^a-z0-9]", "", w.word.lower()):
                times.append(w.start)
    return times


def jersey_hits(video, number, step, log=print):
    import cv2, easyocr
    log(f"Loading number reader for #{number}...")
    reader = easyocr.Reader(["en"], gpu=True)  # falls back to CPU
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    jump = max(1, int(fps * step))
    times, f, n = [], 0, 0
    while f < total:
        cap.set(cv2.CAP_PROP_POS_FRAMES, f)
        ok, frame = cap.read()
        if not ok:
            break
        for _b, text, conf in reader.readtext(frame, allowlist="0123456789"):
            if text.strip() == str(number) and conf > 0.5:
                times.append(f / fps)
                break
        n += 1
        if n % 20 == 0:
            log(f"Looking for #{number}... {100 * f // max(total, 1)}% (seen {len(times)} times)")
        f += jump
    return times


def merge(times, pre, post, gap):
    segs = []
    for t in sorted(times):
        a, b = max(0, t - pre), t + post
        if segs and a <= segs[-1][1] + gap:
            segs[-1][1] = max(segs[-1][1], b)
        else:
            segs.append([a, b])
    return segs


def cut_and_join(video, segs, out):
    tmp = tempfile.mkdtemp()
    parts = []
    for i, (a, b) in enumerate(segs):
        p = os.path.join(tmp, f"p{i:03d}.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(a), "-i", video,
                        "-t", str(b - a), "-c:v", "libx264", "-c:a", "aac", p], check=True)
        parts.append(p)
    lst = os.path.join(tmp, "list.txt")
    with open(lst, "w") as fh:
        fh.write("".join(f"file '{p}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", lst, "-c", "copy", out], check=True)


def run(video, number, name, out, step=2.0, model="small", log=print):
    """Returns True if a reel was written."""
    segs = []
    if name:
        segs += merge(audio_hits(video, name, model, log), pre=8, post=5, gap=4)
    if number:
        segs += merge(jersey_hits(video, number, step, log), pre=3, post=5, gap=6)
    segs.sort()
    merged = []
    for s in segs:
        if merged and s[0] <= merged[-1][1] + 2:
            merged[-1][1] = max(merged[-1][1], s[1])
        else:
            merged.append(list(s))
    if not merged:
        log("No moments found. Try another spelling, a smaller step, or a bigger model.")
        return False
    log(f"Cutting {len(merged)} clips ({sum(b - a for a, b in merged):.0f}s)...")
    cut_and_join(video, merged, out)
    log("Done.")
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--number")
    ap.add_argument("--name")
    ap.add_argument("--out", default="player_reel.mp4")
    ap.add_argument("--step", type=float, default=2.0)
    ap.add_argument("--model", default="small")
    a = ap.parse_args()
    if not a.number and not a.name:
        ap.error("give --number and/or --name")
    run(a.video, a.number, a.name, a.out, a.step, a.model)
