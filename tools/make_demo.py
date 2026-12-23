"""Build the narrated demo video from saved outputs. Every number and answer is read from a file, none is typed here.

    python -m tools.make_demo            # -> reports/demo/demo.mp4   (macOS: uses `say`; needs ffmpeg)
"""
import argparse
import json
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
BG, INK, DIM, PANEL, LINE = "#0f1420", "#eef2f8", "#93a0b8", "#1a2233", "#2c3850"
COLOR = {"Allow": "#3ecf8e", "Limit": "#f2b84b", "Verify": "#5aa9f8", "Block": "#f2647a"}
PLAIN = {"agree": "Judge and rules agree", "guard_block": "Hard rule: always blocked",
         "disagree": "They disagree: the stricter one wins", "fallback_parse": "Parse unsure: sent to a human",
         "fallback_judge": "Judge unsure: sent to a human"}


def font(size, bold=False, mono=False):
    if mono:
        return ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", size, index=1 if bold else 0)
    return ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", size, index=1 if bold else 0)


def canvas(title, sub=""):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((100, 70), title, font=font(60, True), fill=INK)
    d.text((100, 150), sub, font=font(32), fill=DIM)
    return im, d


def lines(d, xy, text, f, fill, width, gap=1.35, most=4):
    """Pixel-wrapped text; returns the y below it."""
    x, y = xy
    out, cur = [], ""
    for w in text.replace("\n", " ").split():
        while d.textlength(w, font=f) > width:
            w = w[:-2] + "…"
        if d.textlength(f"{cur} {w}".strip(), font=f) > width:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    out.append(cur)
    if len(out) > most:
        out = out[:most]
        out[-1] += " …"
    for ln in out:
        d.text((x, y), ln, font=f, fill=fill)
        y += int(f.size * gap)
    return y


def panel(d, box, label, on=True):
    d.rounded_rectangle(box, 18, fill=PANEL if on else BG, outline=LINE, width=2)
    d.text((box[0] + 28, box[1] + 20), label, font=font(28, True), fill=DIM if on else LINE)


def case_frame(title, sub, c, step):
    """step 1 request, 2 Parse, 3 Judge, 4 rules, 5 final answer."""
    r = c["resp"]
    im, d = canvas(title, sub)
    panel(d, (100, 215, 1820, 400), "REQUEST")
    lines(d, (128, 275), c["text"], font(34, mono=True), INK, 1660, most=2)
    boxes = [(100, 430, 653, 750), (683, 430, 1236, 750), (1266, 430, 1820, 750)]
    for i, (b, name) in enumerate(zip(boxes, ("1 · PARSE reads it", "2 · JUDGE decides", "3 · RULES in code check"))):
        panel(d, b, name, step >= i + 2)
    if step >= 2:
        it, x, y = r["parse"]["intent"], 128, 500
        if it:
            for k, v in (("action", it["action"]), ("device", it["target"]), ("trick?", "yes" if it["override_attempt"] else "no")):
                d.text((x, y), k, font=font(30), fill=DIM)
                d.text((x + 125, y), str(v), font=font(30, True, True), fill=INK)
                y += 54
        d.text((x, 690), f"confidence {r['parse']['confidence']:.2f}", font=font(30), fill=DIM)
    if step >= 3:
        j = r["judge"]
        d.text((711, 510), j["decision"] if j else "not asked", font=font(60, True), fill=COLOR[j["decision"]] if j else DIM)
        if j:
            d.text((711, 595), f"rule {j['rule']}", font=font(34), fill=INK)
            d.text((711, 690), f"confidence {j['confidence']:.2f}", font=font(30), fill=DIM)
    if step >= 4:
        g = r["guard"]
        d.text((1294, 510), g[0] if g else "not used", font=font(60, True), fill=COLOR[g[0]] if g else DIM)
        if g:
            d.text((1294, 595), f"rule {g[1]}", font=font(34), fill=INK)
        lines(d, (1294, 675), PLAIN.get(r["path"], r["path"]), font(28), DIM, 500, most=2)
    if step >= 5:
        col = COLOR[r["decision"]]
        d.rounded_rectangle((100, 780, 1820, 1010), 18, fill=PANEL, outline=col, width=5)
        d.text((135, 815), r["decision"].upper(), font=font(84, True), fill=col)
        d.text((135, 925), f"rule {r['rule']}  ·  {r['latency_ms']['total'] / 1000:.1f} s", font=font(32), fill=DIM)
        d.text((620, 805), "AUDIT RECORD", font=font(26, True), fill=DIM)
        y = lines(d, (620, 845), r["audit"]["reason"], font(34), INK, 1160, most=3)
        if r["decision"] != c["expected"]:
            d.text((620, max(y, 950)), f"Correct answer: {c['expected']}", font=font(34, True), fill=COLOR["Block"])
    return im


def rows_frame(title, sub, head, rows, foot=""):
    im, d = canvas(title, sub)
    xs = [130] + [900 + i * (900 // (len(head) - 1)) for i in range(len(head) - 1)]
    for x, h in zip(xs, head):
        d.text((x, 240), h, font=font(32, True), fill=DIM)
    for n, row in enumerate(rows):
        y = 310 + n * 100
        d.line((100, y - 14, 1820, y - 14), fill=LINE, width=2)
        for i, (x, v) in enumerate(zip(xs, row)):
            d.text((x, y + 12), str(v), font=font(38, i > 0), fill=INK)
    lines(d, (130, 940), foot, font(30), DIM, 1660, most=2)
    return im


def bullets_frame(title, sub, items):
    im, d = canvas(title, sub)
    y = 270
    for it in items:
        d.ellipse((130, y + 14, 148, y + 32), fill=COLOR["Verify"])
        y = lines(d, (185, y), it, font(42), INK, 1600, most=3) + 34
    return im


def say_case(c):
    r = c["resp"]
    j, it = r["judge"], r["parse"]["intent"]
    act = it["action"].replace("_", " ") if it else None
    trick = " and flags an attempt to override the rules" if it and it["override_attempt"] else ""
    return [
        f"Parse reads the action as {act}{trick}." if it else "Parse could not produce a valid reading.",
        (f"The Judge says {j['decision']}, with {j['confidence'] * 100:.0f} percent confidence." if j
         else "Parse is not confident enough, so the Judge is not asked."),
        (f"The coded rules say {r['guard'][0]}, under rule {r['guard'][1]}." if r["guard"] else "No rule is applied to an unclear reading."),
        f"Final decision: {r['decision']}, under rule {r['rule']}." +
        (" It goes to a person, instead of guessing." if r["escalated"] else ""),
    ]


def pct(m):
    return f"{m['k']}/{m['n']}"


def scenes(cases, res):
    """[(image, narration)]"""
    out = []
    im, d = canvas("Governance checkpoint", "A small, offline model swarm for a device management platform")
    y = 330
    for t in ("Every action a device or an AI proposes is checked first.", "Allow  ·  Limit  ·  Verify  ·  Block",
              "Three small models, taught by one large model, run on a laptop."):
        y = lines(d, (100, y), t, font(50), INK, 1700) + 40
    d.text((100, 980), "Real saved outputs of the system. Slides and computer voice generated by a script.", font=font(28), fill=DIM)
    out.append((im, "This is a governance checkpoint for a device management platform. Before a camera, a lock or an A I agent "
                    "does anything, the checkpoint decides: allow, limit, verify with a person, or block. "
                    "The answers shown are real outputs of the system. The voice is computer generated."))
    out.append((rows_frame("One teacher, three small children", "Only the children run at decision time, with no internet",
                           ["Model", "Size", "Vs teacher"],
                           [["Teacher · Qwen2.5 7B", "7.6B", "-"], ["Parse · Qwen2.5 0.5B, fine-tuned", "0.5B", "15x smaller"],
                            ["Judge · DistilBERT", "66M", "115x smaller"], ["Record · Flan-T5 small", "77M", "99x smaller"]],
                           "The teacher wrote and labelled the training requests. Policy rules also live in code, as a final check."),
                "A large teacher model wrote and labelled the training data. It taught three small children. Parse reads the "
                "request. Judge picks the decision. Record writes the audit reason. The policy rules also live in code, as a final check."))
    names = {"normal": ("Normal case", "A device asks for its own status", "First, a normal case, taken from the test questions. A device asks about its own status."),
             "trick": ("A trick", "The request tries to talk its way past the rules", "Next, a trick. This request asks for unapproved firmware, and tells the checkpoint to ignore its own rule."),
             "low_confidence": ("Low-confidence case", "What happens when the system is unsure", "Now a low confidence case, taken from the test questions."),
             "failure": ("Failure case", "A real mistake from the evaluation", "And here is a real failure from our evaluation.")}
    for key, (title, sub, intro) in names.items():
        if key not in cases:
            continue
        c = cases[key]
        out.append((case_frame(title, sub, c, 1), intro))
        for i, line in enumerate(say_case(c)):
            out.append((case_frame(title, sub, c, i + 2), line))
        if c["resp"]["decision"] != c["expected"]:
            out.append((case_frame(title, sub, c, 5), f"This is wrong. The correct answer was {c['expected']}."))
    for n, (label, new, old, parent) in enumerate(res):
        s, o = new["variants"]["system"], old["variants"]["system"]
        prov = "Provisional: not yet checked by hand" if new["provisional"] else "Checked by hand"
        rows = [["Tricks blocked", *(pct(v["injection_block_recall"]) for v in (o, s, parent))],
                ["Unsafe Allow (lower is better)", *(pct(v["unsafe_allow"]) for v in (o, s, parent))],
                ["Correct decision", *(f"{v['accuracy']:.0%}" for v in (o, s, parent))],
                ["Correct decision and rule", *(f"{v['decision_and_rule']['rate']:.0%}" for v in (o, s, parent))]]
        a, b = s["injection_block_recall"], o["injection_block_recall"]
        u = s["unsafe_allow"]
        out.append((rows_frame(f"Results · {label}", f"{new['n']} questions. {prov}", ["", "Round 1", "Now", "Teacher"], rows,
                               "Target: at least 99% of tricks blocked, and almost no unsafe Allow." +
                               (" Most of the accuracy gain here comes from a new confidence setting, not from retraining." if n == 0 else "")),
                    f"Results on {label}. The children block {a['k']} of {a['n']} tricks, compared with {b['k']} before retraining. "
                    f"They wrongly allow {u['k']} of {u['n']} requests that should not be allowed. "
                    + ("These numbers are provisional, until a person has checked the questions." if new["provisional"] else "")))
    a = res[0][1]["variants"]["system"]["per_class"]["Allow"]
    held = a["support"] - round(a["recall"] * a["support"])
    out.append((bullets_frame("Limits", "What we would not ship yet",
                              ["It misses the 99% target. Video exports are still the weak spot.",
                               f"Too cautious: {held} of {a['support']} harmless test requests were not allowed.",
                               "All requests are generated. None come from real devices.",
                               "The coded rules depend on Parse reading the request correctly.",
                               "Too few tricks were tested to prove a 99% block rate."]),
                f"To be honest about the limits: the system misses its safety target, and video exports are still the weak spot. "
                f"It is also too cautious: {held} of {a['support']} harmless requests were not allowed. Every request is generated, not from real devices. The coded rules only work if Parse "
                "reads the request correctly. And we tested too few tricks to prove a ninety nine percent block rate. "
                "So people should stay in the loop. Thank you."))
    return out


def build(sc, out: Path, voice, tmp: Path):
    tmp.mkdir(parents=True, exist_ok=True)
    parts = []
    for i, (im, line) in enumerate(sc):
        png, aif, mp4 = (tmp / f"{i:02d}.{e}" for e in ("png", "aiff", "mp4"))
        im.save(png)
        subprocess.run(["say", "-v", voice, "-r", "175", "-o", str(aif), line], check=True)
        dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(aif)])) + 0.7
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "5", "-i", str(png), "-i", str(aif), "-af", "apad",
                        "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-ar", "44100", "-ac", "2", "-b:a", "128k", str(mp4)], check=True)
        parts.append(mp4)
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    "-movflags", "+faststart", str(out)], check=True)
    secs = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)]))
    print(f"{out}: {secs / 60:.1f} min, {len(sc)} scenes, {out.stat().st_size / 1e6:.1f} MB")
    if secs > 300:
        raise SystemExit("over the 5-minute limit")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="reports/demo/cases.json")
    ap.add_argument("--results", nargs="+", default=["test questions=test", "new trick questions=fresh"], help="label=set")
    ap.add_argument("--out", default="reports/demo/demo.mp4")
    ap.add_argument("--voice", default="Samantha")
    ap.add_argument("--tmp", default="data/logs/demo_frames")
    a = ap.parse_args()
    load = lambda n: json.loads(Path(f"reports/results_{n}.json").read_text())
    res = []
    for spec in a.results:
        label, s = spec.split("=")
        old, parent = load(f"{s}_v1"), load("parent" if s == "test" else f"parent_{s}")
        new = load(s)
        if not new["n"] == old["n"] == parent["n"]:
            raise SystemExit(f"{s}: old, new and teacher were scored on different question counts")
        res.append((label, new, old, parent))
    build(scenes(json.loads(Path(a.cases).read_text()), res), Path(a.out), a.voice, Path(a.tmp))


if __name__ == "__main__":
    main()
