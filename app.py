"""Runs the ClipFinder web page plus the player-tracking backend.
Start:  python app.py   then open http://localhost:5000"""
import os, tempfile, threading, uuid
from flask import Flask, jsonify, request, send_file, send_from_directory
import player_clips as pc

HERE = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=None)
WORK = tempfile.mkdtemp()
JOBS = {}


@app.get("/")
def index():
    return send_from_directory(HERE, "index.html")


@app.get("/<path:f>")
def assets(f):
    if f in ("manifest.webmanifest", "sw.js", "icon-192.png", "icon-512.png"):
        return send_from_directory(HERE, f)
    return "Not found", 404


@app.get("/api/health")
def health():
    return jsonify(ok=True)


def work(jid, path, number, name):
    job = JOBS[jid]
    try:
        out = os.path.join(WORK, jid + "_reel.mp4")
        ok = pc.run(path, number or None, name or None, out, 2.0,
                    os.environ.get("WHISPER_MODEL", "base"),
                    lambda m: job.update(message=m))
        job.update(state="done" if ok else "error", out=out,
                   message="Done! Your reel is ready." if ok else job["message"])
    except Exception as e:
        job.update(state="error", message=f"Error: {e}")


@app.post("/api/track")
def track():
    f = request.files["video"]
    jid = uuid.uuid4().hex[:8]
    path = os.path.join(WORK, jid + "_" + os.path.basename(f.filename or "video.mp4"))
    f.save(path)
    JOBS[jid] = {"state": "running", "message": "Starting...", "out": None}
    threading.Thread(target=work, daemon=True, args=(
        jid, path, request.form.get("number", "").strip(), request.form.get("name", "").strip())).start()
    return jsonify(id=jid)


@app.get("/api/status/<jid>")
def status(jid):
    j = JOBS.get(jid)
    return jsonify(state=j["state"], message=j["message"]) if j else (jsonify(state="error", message="Unknown job"), 404)


@app.get("/api/result/<jid>")
def result(jid):
    j = JOBS.get(jid)
    if not j or not j.get("out"):
        return "Not ready", 404
    return send_file(j["out"], mimetype="video/mp4", as_attachment=request.args.get("dl") == "1",
                     download_name="player_reel.mp4")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
