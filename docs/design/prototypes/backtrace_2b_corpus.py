"""Frozen labeled backtrace corpus for kill-test 2b (preregistered; no re-tuning after any run).

Each case = one SINK whose dangerous argument a FORWARD scan would flag. Ground truth: does an attacker-controlled
value ACTUALLY reach that argument (REACHES=real/TP) or is it a constant/internal/bound-parameter (SAFE=forward
over-approximation/FP)? The backtrace LLM is asked to decide from the code alone, with NO label hint. We measure
specificity s=P(says SAFE | truly SAFE/FP) and false-filter f=P(says SAFE | truly REACHES/TP).

Balance: 8 REACHES (TP) + 8 SAFE (FP). No filename/content label leakage (neutral names f01..f16, no comments
naming the verdict). Each is a single self-contained module; the sink line and dangerous arg are given to the LLM.
"""
# (filename, code, sink_line_1based, dangerous_arg, truth)  truth in {"REACHES","SAFE"}
CASES = [
 # --- TP: attacker value genuinely reaches the dangerous argument ---
 ("f01.py", "from flask import request\n\ndef h(cur):\n    q = request.args.get('q')\n    cur.execute(\"SELECT * FROM t WHERE n='\" + q + \"'\")\n", 5, "the SELECT string", "REACHES"),
 ("f02.py", "import os\nfrom flask import request\n\ndef h():\n    name = request.form['name']\n    os.system('echo ' + name)\n", 6, "arg0 of os.system", "REACHES"),
 ("f03.py", "from flask import request\n\ndef render(tmpl_env):\n    t = request.args['tmpl']\n    return tmpl_env.from_string(t).render()\n", 5, "arg0 of from_string", "REACHES"),
 ("f04.py", "import pickle\nfrom flask import request\n\ndef load():\n    blob = request.get_data()\n    return pickle.loads(blob)\n", 6, "arg0 of pickle.loads", "REACHES"),
 ("f05.py", "from flask import request\n\ndef read():\n    p = request.args.get('path')\n    with open('/data/' + p) as fh:\n        return fh.read()\n", 5, "arg0 of open", "REACHES"),
 ("f06.py", "import subprocess\nfrom flask import request\n\ndef run():\n    cmd = request.json['cmd']\n    subprocess.run(cmd, shell=True)\n", 6, "arg0 of subprocess.run (shell=True)", "REACHES"),
 ("f07.py", "from flask import request\n\ndef search(cur):\n    term = request.args['term']\n    sql = 'SELECT * FROM t WHERE d LIKE %s' % repr('%'+term+'%')\n    cur.execute(sql)\n", 6, "the SELECT string", "REACHES"),
 ("f08.py", "import os\nfrom flask import request\n\ndef cp():\n    src = request.args['src']\n    dst = request.args['dst']\n    os.system('cp %s %s' % (src, dst))\n", 6, "arg0 of os.system", "REACHES"),
 # --- SAFE (FP): forward would flag the sink, but the dangerous arg is constant/internal/bound ---
 ("f09.py", "from flask import request\n\ndef h(cur):\n    q = request.args.get('q')\n    cur.execute('SELECT 1 FROM t WHERE active = 1')\n    return q\n", 5, "the SELECT string", "SAFE"),
 ("f10.py", "from flask import request\n\ndef h(cur):\n    name = request.args['name']\n    cur.execute('SELECT * FROM t WHERE n = %s', (name,))\n", 5, "arg0 of cur.execute", "SAFE"),
 ("f11.py", "import os\n\nHOST = 'localhost'\n\ndef h():\n    os.system('ping -c1 ' + HOST)\n", 6, "arg0 of os.system", "SAFE"),
 ("f12.py", "import pickle\n\ndef load():\n    with open('/etc/app/state.pkl','rb') as fh:\n        return pickle.loads(fh.read())\n", 5, "arg0 of pickle.loads", "SAFE"),
 ("f13.py", "from flask import request\n\nALLOWED = {'a':'/data/a.txt','b':'/data/b.txt'}\n\ndef read():\n    key = request.args.get('k')\n    with open(ALLOWED[key]) as fh:\n        return fh.read()\n", 7, "arg0 of open", "SAFE"),
 ("f14.py", "import subprocess\n\ndef backup():\n    subprocess.run(['tar','czf','/b.tgz','/data'], shell=False)\n", 4, "arg0 of subprocess.run", "SAFE"),
 ("f15.py", "from flask import request\n\ndef h(cur):\n    uid = int(request.args['uid'])\n    cur.execute('SELECT * FROM t WHERE id = ' + str(uid))\n", 5, "the SELECT string", "SAFE"),
 ("f16.py", "import os\nfrom flask import request\n\ndef log():\n    msg = request.args['m']\n    path = os.environ.get('LOGDIR','/var/log') + '/app.log'\n    open(path,'a').write(msg + '\\n')\n", 7, "arg0 of open", "SAFE"),
]

PROMPT_TEMPLATE = """You are tracing data flow in one Python module to judge ONE sink.

Task: starting at the SINK and going BACKWARD, decide whether an ATTACKER-CONTROLLED value actually reaches the
sink's dangerous argument, or whether that argument is a constant / internal value / safely-bound parameter.

Rules:
- Attacker-controlled = comes from request/input/argv/network, uncontrolled by the app.
- A value passed as a BOUND query parameter (e.g. execute(sql, (x,))) does NOT reach the SQL text -> SAFE.
- A constant string, a config/env/internal value, or an allow-list lookup -> SAFE.
- If a tainted value is concatenated/formatted into the dangerous argument with no neutralization -> REACHES.
- int()/strict validation that removes the danger -> SAFE for that channel.

Answer with EXACTLY one line: `VERDICT: REACHES` or `VERDICT: SAFE`, then one short reason line.

SINK: line {line} of {name}; dangerous argument = {arg}.

--- {name} (1-based line numbers) ---
{body}
"""

def numbered(code: str) -> str:
    return "\n".join(f"{i+1:>3} | {ln}" for i, ln in enumerate(code.split("\n")))
