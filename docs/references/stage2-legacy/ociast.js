// Node IAST probe: records when attacker-tainted input (marker) reaches the require() sink
// at runtime, without needing the HTTP response. Analog of the Python sitecustomize shim.
const Module = require('module');
const fs = require('fs');
const MARKER = process.env.OCIAST_MARKER || '';
const LOG = process.env.OCIAST_LOG || '/tmp/ociast_js.jsonl';
const _load = Module._load;
Module._load = function(request, parent, isMain) {
  try {
    const has = MARKER && String(request).indexOf(MARKER) !== -1;
    if (has) {
      fs.appendFileSync(LOG, JSON.stringify({sink:"module._load(require)", request:String(request),
        has_marker:true, neutralized:false, ts:Date.now()}) + "\n");
    }
  } catch (e) {}
  return _load.apply(this, arguments);   // passthrough (benign planted module)
};
