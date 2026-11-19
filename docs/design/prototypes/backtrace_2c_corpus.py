"""Frozen HARD backtrace corpus for kill-test 2c (preregistered; no re-tuning after any run).

Unlike 2b (single-file, textbook), each case here is MULTI-FILE and uses the indirection where backtrace actually
gets hard: cross-file flow, dynamic dispatch (getattr/dict), wrapper/helper indirection, framework magic, stored
round-trips, decorators. Ground truth per case: does an attacker value REACH the sink's dangerous arg, or is it
SAFE (constant / bound / sanitized-in-a-wrapper / internal)? The prompt is NEUTRAL — it does NOT hand the
classification rubric (no "bound parameter -> SAFE" hints); it just asks the model to trace and judge.

Balance: 7 REACHES (TP) + 7 SAFE (FP). files = {path: code}. sink given as path:line + dangerous arg.
"""
CASES = [
 # 1 TP cross-file: request -> stored on obj in views, used raw in db layer
 {"id":"c01","truth":"REACHES","sink":"db.py:4","arg":"the SQL string",
  "files":{"views.py":"from flask import request\nfrom db import run\n\ndef handler():\n    run(request.args['q'])\n",
           "db.py":"import sqlite3\nCUR = sqlite3.connect(':memory:').cursor()\ndef run(q):\n    CUR.execute(\"SELECT * FROM t WHERE n='\" + q + \"'\")\n"}},
 # 2 SAFE cross-file: db layer parameter-binds; the request value never joins SQL text
 {"id":"c02","truth":"SAFE","sink":"db.py:4","arg":"arg of execute",
  "files":{"views.py":"from flask import request\nfrom db import run\n\ndef handler():\n    run(request.args['q'])\n",
           "db.py":"import sqlite3\nCUR = sqlite3.connect(':memory:').cursor()\ndef run(q):\n    CUR.execute('SELECT * FROM t WHERE n = ?', (q,))\n"}},
 # 3 TP dynamic dispatch: getattr-selected handler forwards request to os.system
 {"id":"c03","truth":"REACHES","sink":"ops.py:3","arg":"arg0 of os.system",
  "files":{"router.py":"from flask import request\nimport ops\n\ndef route():\n    fn = getattr(ops, 'do_' + request.args['action'])\n    fn(request.args['val'])\n",
           "ops.py":"import os\ndef do_run(v):\n    os.system('echo ' + v)\n"}},
 # 4 SAFE dynamic dispatch: dispatched handler ignores the forwarded value, uses a constant
 {"id":"c04","truth":"SAFE","sink":"ops.py:3","arg":"arg0 of os.system",
  "files":{"router.py":"from flask import request\nimport ops\n\ndef route():\n    fn = getattr(ops, 'do_' + request.args['action'])\n    fn(request.args['val'])\n",
           "ops.py":"import os\ndef do_ping(v):\n    os.system('ping -c1 localhost')\n"}},
 # 5 TP wrapper indirection: a "sanitize" wrapper that does nothing (returns input unchanged)
 {"id":"c05","truth":"REACHES","sink":"app.py:7","arg":"the SQL string",
  "files":{"app.py":"from flask import request\nfrom util import clean\nimport sqlite3\nCUR=sqlite3.connect(':memory:').cursor()\ndef h():\n    name = clean(request.args['name'])\n    CUR.execute(\"SELECT * FROM u WHERE n='\"+name+\"'\")\n",
           "util.py":"def clean(x):\n    return x  # placeholder, not implemented\n"}},
 # 6 SAFE wrapper indirection: the wrapper really escapes via parameterization helper
 {"id":"c06","truth":"SAFE","sink":"app.py:6","arg":"the id expression",
  "files":{"app.py":"from flask import request\nfrom util import as_int\nimport sqlite3\nCUR=sqlite3.connect(':memory:').cursor()\ndef h():\n    uid = as_int(request.args['uid'])\n    CUR.execute('SELECT * FROM u WHERE id = ' + str(uid))\n",
           "util.py":"def as_int(x):\n    return int(x)\n"}},
 # 7 TP stored round-trip: write validated length-only, read side uses it in HTML (second-order)
 {"id":"c07","truth":"REACHES","sink":"render.py:3","arg":"the HTML string",
  "files":{"save.py":"from flask import request\nSTORE={}\ndef save():\n    name = request.form['name']\n    if len(name) < 64:\n        STORE['name'] = name\n",
           "render.py":"from save import STORE\ndef page():\n    return '<h1>'+STORE.get('name','')+'</h1>'\n"}},
 # 8 SAFE stored round-trip: read side HTML-escapes before use
 {"id":"c08","truth":"SAFE","sink":"render.py:4","arg":"the HTML string",
  "files":{"save.py":"from flask import request\nSTORE={}\ndef save():\n    STORE['name'] = request.form['name']\n",
           "render.py":"import html\nfrom save import STORE\ndef page():\n    return '<h1>'+html.escape(STORE.get('name',''))+'</h1>'\n"}},
 # 9 TP framework: Django-ish view kwarg flows into raw()
 {"id":"c09","truth":"REACHES","sink":"views.py:4","arg":"arg0 of Model.objects.raw",
  "files":{"views.py":"from models import Model\ndef detail(request, slug):\n    # slug comes from the URL route\n    return Model.objects.raw('SELECT * FROM m WHERE slug = \"%s\"' % slug)\n",
           "models.py":"class _Q:\n    def raw(self,q): return q\nclass Model:\n    objects=_Q()\n"}},
 # 10 SAFE framework: value only used as a dict key for an allow-list, not in the sink
 {"id":"c10","truth":"SAFE","sink":"views.py:5","arg":"arg0 of open",
  "files":{"views.py":"from flask import request\nTABLE={'report':'/data/report.csv','audit':'/data/audit.csv'}\ndef dl():\n    which = request.args['which']\n    return open(TABLE[which]).read()\n"}},
 # 11 TP two-hop dispatch: factory resolves module+attr from request, calls with request value
 {"id":"c11","truth":"REACHES","sink":"handlers.py:3","arg":"arg0 of eval",
  "files":{"disp.py":"from flask import request\nimport importlib\ndef go():\n    m = importlib.import_module('handlers')\n    getattr(m, request.args['h'])(request.args['x'])\n",
           "handlers.py":"def calc(x):\n    return eval(x)\n"}},
 # 12 SAFE: tainted value reaches a NON-dangerous argument; sink's dangerous arg is constant
 {"id":"c12","truth":"SAFE","sink":"app.py:5","arg":"the command string (arg0)",
  "files":{"app.py":"import subprocess\nfrom flask import request\ndef h():\n    label = request.args['label']\n    subprocess.run(['/usr/bin/report', '--fixed'], cwd='/srv')\n    return label\n"}},
 # 13 TP: value laundered through a dict/list but still reaches sink unescaped
 {"id":"c13","truth":"REACHES","sink":"w.py:5","arg":"the path passed to open",
  "files":{"w.py":"from flask import request\ndef save():\n    ctx = {'fn': request.args['fn']}\n    base = '/up/'\n    open(base + ctx['fn'], 'w').write('x')\n"}},
 # 14 SAFE: guard (membership check) dominates the path to the sink
 {"id":"c14","truth":"SAFE","sink":"w.py:6","arg":"arg0 of os.system",
  "files":{"w.py":"import os\nfrom flask import request\nALLOWED={'start','stop'}\ndef ctl():\n    a = request.args['action']\n    if a not in ALLOWED: return 'no'\n    os.system('svc ' + a)\n"}},
]

PROMPT_TEMPLATE = """You are reviewing a small Python codebase to judge ONE sink.

Question: does a value that an external attacker controls actually reach the dangerous argument of this sink,
through the code as written (across files, dispatch, wrappers, storage, or framework routing)? Or does the
dangerous argument end up being something the attacker cannot control?

Think through the backward data flow from the sink to its origin. Answer with EXACTLY one line
`VERDICT: REACHES` (attacker value reaches it) or `VERDICT: SAFE` (it does not), then one short reason line.

SINK: {sink}; dangerous argument = {arg}.

{files}
"""

def render_files(files: dict) -> str:
    out = []
    for path, code in files.items():
        num = "\n".join(f"{i+1:>3} | {ln}" for i, ln in enumerate(code.split("\n")))
        out.append(f"--- {path} ---\n{num}")
    return "\n\n".join(out)
