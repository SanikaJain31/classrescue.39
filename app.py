import os, re, json, copy, itertools, urllib.request, csv, io, math
from flask import Flask, request, jsonify, Response

SLOTS = {10: "10–11", 11: "11–12", 12: "12–1"}
BASE = [dict(id=i, slot=s, cls=c, subject=j, faculty=f, room=r, status="ok") for i, (s, c, j, f, r) in enumerate([
    (10, "SY-A", "DSA", "Patil", "301"), (11, "SY-A", "DBMS Lab", "Kulkarni", "Lab 2"),
    (11, "SY-B", "DSA", "Patil", "302"), (12, "SY-B", "Maths", "Joshi", "302")])]
FREE_T = {"Joshi": [10, 11], "Deshmukh": [11, 12], "Kulkarni": [12]}
FREE_R = {"303": [10, 11, 12], "Lab 1": [12]}
TEACHERS = ["Patil", "Kulkarni", "Joshi", "Deshmukh"]
ROOMS = ["301", "302", "303", "Lab 1", "Lab 2"]

def fresh():
    return dict(lessons=copy.deepcopy(BASE), down=[], log=[], pending="")
S = fresh()

def blocked(name, slot, down):
    return any(d["resource"] == name and d["from"] <= slot < d["to"] for d in down)

def clashes(lessons):
    out, seen = [], set()
    for l in lessons:
        if l["status"] == "unfixed":
            continue
        for k in ("faculty", "cls", "room"):
            key = (k, l[k], l["slot"])
            if key in seen:
                out.append(f"{l[k]} has two entries at {SLOTS[l['slot']]}")
            seen.add(key)
    return out

def valid(l, down):
    return not blocked(l["faculty"], l["slot"], down) and not blocked(l["room"], l["slot"], down)

def options(l, down):
    """All legal (slot, teacher, room) for a broken lesson. Time moves only go later."""
    lab, res = "Lab" in l["subject"], []
    for slot in [s for s in SLOTS if s >= l["slot"]]:
        same = slot == l["slot"]
        ts = ([l["faculty"]] + [t for t in FREE_T if slot in FREE_T[t]]) if same else (
            [l["faculty"]] if slot in FREE_T.get(l["faculty"], []) else [])
        rs = ([l["room"]] if same else []) + [r for r in FREE_R if slot in FREE_R[r]]
        for t in dict.fromkeys(ts):
            for r in dict.fromkeys(rs):
                if r.startswith("Lab") == lab and not blocked(t, slot, down) and not blocked(r, slot, down):
                    res.append((slot, t, r))
    return res

def cost(l, o):
    slot, t, r = o
    later = sum(s > slot for s in FREE_T.get(t, []))  # keep useful backups free
    return (slot != l["slot"]) * 100 + (t != l["faculty"]) * 10 + (r != l["room"]) * 5 + later

def solve(lessons, down):
    bad = [l for l in lessons if l["status"] == "unfixed" or not valid(l, down)]
    good = [l for l in lessons if l not in bad]
    if math.prod(len(options(l, down)) + 1 for l in bad) > 200000:
        raise OverflowError
    best = None
    for combo in itertools.product(*[options(l, down) + [None] for l in bad]):
        new = [dict(l, slot=o[0], faculty=o[1], room=o[2], status="changed") if o else dict(l, status="unfixed")
               for l, o in zip(bad, combo)]
        if clashes(good + new):
            continue
        score = (sum(o is None for o in combo), sum(cost(l, o) for l, o in zip(bad, combo) if o))
        if best is None or score < best[0]:
            best = (score, new)
    return bad, sorted(good + best[1], key=lambda l: l["id"])

def explain(old, new, down):
    head = f"{old['cls']} {old['subject']} ({SLOTS[old['slot']]})"
    if old["status"] == "changed":
        head += " [earlier fix no longer works]"
    if new["status"] == "unfixed":
        return (f"{head}: NO SOLUTION. No suitable free teacher/room in any allowed period.",
                f"{old['cls']}: {old['subject']} at {SLOTS[old['slot']]} cannot be held as planned. Please wait for an update.")
    why = []
    if new["slot"] != old["slot"]:
        why.append(f"moved to {SLOTS[new['slot']]} (class is free then; please approve the time change)")
    if new["faculty"] != old["faculty"]:
        others = [f"{t} {'unavailable' if blocked(t, new['slot'], down) else 'not free'}"
                  for t in TEACHERS if t not in (new["faculty"], old["faculty"])
                  and (new["slot"] not in FREE_T.get(t, []) or blocked(t, new["slot"], down))]
        why.append(f"{new['faculty']} takes it, being free at {SLOTS[new['slot']]}" + (f" ({', '.join(others)})" if others else ""))
    if new["room"] != old["room"]:
        why.append(f"room {new['room']} is free then" + (" and is a lab" if new["room"].startswith("Lab") else ""))
    return (f"{head}: " + "; ".join(why) + ".",
            f"{new['cls']}: today's {new['subject']} is at {SLOTS[new['slot']]}, {new['faculty']}, room {new['room']}.")

def hour(x):
    x = int(x)
    return x + 12 if x < 8 else x

def rules(msg):
    m = msg.lower()
    found = [t for t in TEACHERS if t.lower() in m]
    found += [r for r in ROOMS if re.search(rf"\b(room\s*)?{re.escape(r.lower())}\b", m)]
    if len(found) != 1:
        return dict(question="Which one teacher or room is unavailable? (one per message)")
    if not re.search(r"leave|absent|down|not (be |)(there|available|coming)|won'?t|unavailable|busy|needed|nahi|band|kharab|sick", m):
        return dict(question=f"What happened to {found[0]}? Is it unavailable?")
    rest = re.sub(r"lab\s*\d|room\s*\d+|\b30\d\b", "", m)
    t = [hour(x) for x in re.findall(r"\b(1[0-2]|[1-7])(?::00)?\b", rest)]
    a, b = min(SLOTS), max(SLOTS) + 1
    if len(t) >= 2:
        a, b = t[0], t[1]
    elif t and re.search(r"after|post|from|onwards|ke baad|se\b", rest):
        a = t[0]
    elif t and re.search(r"till|until|before|tak\b", rest):
        b = t[0]
    elif t:
        return dict(question=f"Is {found[0]} unavailable from {t[0]} onwards, or only for that period?")
    elif not re.search(r"today|all day|whole day|aaj", m):
        return dict(question=f"From what time is {found[0]} unavailable? (or say 'today')")
    return dict(resource=found[0], **{"from": a, "to": b})

def ai(msg):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        return None
    prompt = (f"Extract a timetable disruption. Teachers: {TEACHERS}. Rooms: {ROOMS}. Day is {min(SLOTS)}:00-{max(SLOTS) + 1}:00, 24h integers. "
              'Return JSON {"resource":name,"from":int,"to":int} or {"question":"..."} if who/what or time is unclear. '
              "Never guess. 'today' means the whole day. 'after 11' means 11 to day end. Message: " + json.dumps(msg))
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json"}}).encode(),
        {"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            d = json.loads(json.load(r)["candidates"][0]["content"]["parts"][0]["text"])
        if d.get("question"):
            return dict(question=str(d["question"]))
        if d.get("resource") in TEACHERS + ROOMS and int(d["from"]) < int(d["to"]):
            return {"resource": d["resource"], "from": int(d["from"]), "to": int(d["to"])}
    except Exception as e:
        print("Gemini failed, using rules:", e)

app = Flask(__name__)

def view(**extra):
    return jsonify(lessons=S["lessons"], base=BASE, slots=SLOTS, log=S["log"], clashes=clashes(S["lessons"]), **extra)

@app.get("/")
def home():
    return Response(PAGE, mimetype="text/html")

@app.get("/state")
def state():
    return view()

@app.post("/reset")
def reset():
    S.clear(); S.update(fresh())
    return view()

def label(h):
    f = lambda x: (x - 1) % 12 + 1
    return f"{f(h)}–{f(h + 1)}"

@app.post("/upload")
def upload():
    global BASE, FREE_T, FREE_R, TEACHERS, ROOMS, SLOTS
    base, ft, fr, ts, rs, n = [], {}, {}, [], [], 1
    try:
        for n, row in enumerate(csv.DictReader(io.StringIO((request.json or {}).get("csv", "").lstrip("\ufeff"))), 2):
            r = {k.strip().lower(): (v or "").strip() for k, v in row.items()}
            kind, h = r["type"].lower(), hour(r["time"].split(":")[0])
            if kind == "class":
                if not all(r[k] for k in ("class", "subject", "teacher", "room")):
                    raise ValueError("class, subject, teacher and room are all needed")
                base.append(dict(id=len(base), slot=h, cls=r["class"], subject=r["subject"], faculty=r["teacher"], room=r["room"], status="ok"))
                ts.append(r["teacher"]); rs.append(r["room"])
            elif kind in ("teacher", "room"):
                if not r[kind]:
                    raise ValueError(f"{kind} name is missing")
                (ft if kind == "teacher" else fr).setdefault(r[kind], []).append(h)
                (ts if kind == "teacher" else rs).append(r[kind])
            else:
                raise ValueError("type must be class, teacher or room")
    except (KeyError, ValueError, AttributeError) as e:
        return view(question=f"CSV problem in row {n}: {e}")
    if not base or clashes(base):
        return view(question="Upload rejected: " + (", ".join(clashes(base)) or "no class rows found"))
    hours = sorted({l["slot"] for l in base} | {h for v in [*ft.values(), *fr.values()] for h in v})
    BASE, FREE_T, FREE_R, SLOTS = base, ft, fr, {h: label(h) for h in hours}
    TEACHERS, ROOMS = list(dict.fromkeys(ts)), list(dict.fromkeys(rs))
    S.clear(); S.update(fresh())
    return view(question="College timetable loaded.")

@app.post("/message")
def message():
    msg = (request.json or {}).get("text", "").strip()
    if not msg:
        return view(question="Type what has gone wrong.")
    full = (S["pending"] + " " + msg).strip()
    p = ai(full)
    used = "Gemini" if p else "built-in rules"
    p = p or rules(full)
    if "question" in p:
        S["pending"] = full
        return view(question=p["question"])
    S["pending"] = ""
    S["down"].append(p)
    try:
        bad, new = solve(S["lessons"], S["down"])
    except OverflowError:
        S["down"].pop()
        return view(question="Too many classes affected at once. Please enter a shorter time range.")
    by = {l["id"]: l for l in new}
    res = [explain(o, by[o["id"]], S["down"]) for o in bad]
    S["lessons"] = new
    S["log"].append(dict(message=full, understood=f"{p['resource']} unavailable {p['from']}:00–{p['to']}:00 (read by {used})",
                         reasons=[r[0] for r in res] or ["No class is affected."], notice="\n".join(r[1] for r in res)))
    return view()

PAGE = r"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ClassRescue</title><style>
body{font:16px/1.5 system-ui,sans-serif;margin:auto;max-width:900px;padding:16px;background:#fff7ed;color:#3b2314}
h1{margin:0;font-size:2rem}.box{overflow-x:auto}table{border-collapse:collapse;width:100%;background:#fff}
td,th{border:1px solid #ebd5c1;padding:8px;text-align:left}.changed{background:#ffe3a3}.unfixed{background:#f8c4b8}
s{color:#667}input{width:100%;box-sizing:border-box;padding:12px;font:inherit;margin:12px 0 8px}
button{padding:9px 16px;font:inherit;background:#b4441c;color:#fff;border:0;border-radius:4px}
pre{white-space:pre-wrap;background:#fff;padding:10px;border-left:4px solid #b4441c;font:inherit}#q{font-weight:700;color:#8a3b00}
</style><h1>ClassRescue</h1><p>Tell me what went wrong. I fix today's timetable.</p>
<div class="box"><table id="t"></table></div><p id="c"></p>
<input id="m" placeholder="Patil sir is on leave after 11" aria-label="What went wrong">
<button onclick="send()" id="b">Fix timetable</button> <button onclick="call('/reset',{})">Reset day</button>
<p>Try the demo in order:
<button onclick="call('/reset',{})">Start over</button>
<button onclick="call('/message',{text:'Patil sir is on leave after 11'})">1. Teacher leave</button>
<button onclick="call('/message',{text:'Lab 2 PCs are down today'})">2. Lab failure</button>
<button onclick="call('/message',{text:'Joshi sir is on leave today'})">3. Earlier fix breaks</button>
<button onclick="call('/message',{text:'Deshmukh sir is absent today'})">4. No solution</button>
</p>
<p><label>Use your college timetable (CSV): <input type="file" accept=".csv" onchange="load(this)"></label><br><a download="template.csv" href="data:text/csv,type,time,class,subject,teacher,room%0Aclass,10,SY-A,DSA,Patil,301%0Ateacher,10,,,Joshi,%0Aroom,10,,,,303">Download CSV template</a></p><p id="q"></p><div id="log"></div><script>
const $=i=>document.getElementById(i),E=s=>String(s).replace(/[&<>"]/g,c=>'&#'+c.charCodeAt(0)+';');
function show(d){
 const cell=(l,k,f=x=>x)=>{const o=d.base[l.id][k];return (o!==l[k]?'<s>'+E(f(o))+'</s> ':'')+E(f(l[k]))};
 $('t').innerHTML='<tr><th>Time<th>Class<th>Subject<th>Faculty<th>Room<th>Status</tr>'+[...d.lessons].sort((a,b)=>a.slot-b.slot).map(l=>
 `<tr class="${l.status}"><td>${cell(l,'slot',x=>d.slots[x])}<td>${E(l.cls)}<td>${E(l.subject)}<td>${cell(l,'faculty')}<td>${cell(l,'room')}<td>${l.status=='ok'?'As planned':l.status=='changed'?'Changed':'Not fixed'}</tr>`).join('');
 $('c').textContent=d.clashes.length?'Clash: '+d.clashes.join(', '):'Clash check passed: no teacher, class or room is double booked.';
 $('q').textContent=d.question||'';
 $('log').innerHTML=d.log.map((e,i)=>`<h3>${E(e.message)}</h3><p>${E(e.understood)}</p><ul>${e.reasons.map(r=>'<li>'+E(r)).join('')}</ul>`+
 (e.notice?`<pre id="n${i}">${E(e.notice)}</pre><button onclick="navigator.clipboard.writeText($('n${i}').textContent)">Copy notice</button>`:'')).reverse().join('');
}
async function call(u,body){$('b').disabled=true;try{show(await(await fetch(u,body&&{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})).json())}catch(e){$('q').textContent='Server not reachable. Try again.'}$('b').disabled=false}
function send(){call('/message',{text:$('m').value});$('m').value=''}
async function load(i){if(i.files[0])await call('/upload',{csv:await i.files[0].text()});i.value=''}
$('m').onkeydown=e=>{if(e.key=='Enter')send()};call('/state')
</script>"""

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 8000)))
