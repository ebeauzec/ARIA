"""A switch card's "Latest Supported" is never a fixed release: it comes from the baseline kept for the model, else says none is tracked.
ARIA_APP_JS replaces the source file for mutation checks."""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
APP = os.environ.get("ARIA_APP_JS") or str(ROOT / "app.js")
H = r"""
const fs=require('fs'),vm=require('vm');const src=fs.readFileSync(process.argv[2],'utf8');
const fn=n=>{const i=src.indexOf('function '+n+'(');return src.slice(i,src.indexOf('\n}\n',i)+3)};
const rec=process.argv[3]==='none'?null:process.argv[3];
const ctx={_dfSwBaseline:()=>({recommended:rec,key:"Cisco NX-OS"})};vm.createContext(ctx);
vm.runInContext(fn('getSwitchLatestSupportedVersion')+fn('getLatestSupportedVersion').slice(0,0)+'\nthis.f=getSwitchLatestSupportedVersion;',ctx);
console.log(JSON.stringify(ctx.f(JSON.parse(process.argv[4]))));
"""
def run(rec, sw):
    if not NODE: raise unittest.SkipTest("node")
    d = tempfile.mkdtemp(); h = Path(d) / "h.js"; h.write_text(H, encoding="utf-8")
    o = subprocess.run([NODE, str(h), APP, rec, json.dumps(sw)], capture_output=True, text=True, encoding="utf-8"); shutil.rmtree(d, ignore_errors=True)
    assert o.returncode == 0, o.stderr
    return json.loads(o.stdout)

class T(unittest.TestCase):
    def test_untracked_model_names_no_release(self):
        self.assertEqual(run("none", {"model": "Cisco Nexus 9k (Management)", "firmware": "NX-OS 10.4(4)"}), "not tracked for this model")
    def test_tracked_model_uses_its_baseline(self):
        self.assertEqual(run("10.4.2", {"model": "Cisco Nexus 9k", "firmware": "x"}), "Cisco NX-OS 10.4.2")
    def test_unknown_vendor_is_not_tracked_either(self):
        self.assertEqual(run("none", {"model": "Foo"}), "not tracked for this model")


class NoFixedFallbacks(unittest.TestCase):
    def test_no_invented_release_fallbacks(self):
        s = Path(APP).read_text(encoding="utf-8")
        for bad in ('|| { recommended: "9.3(12)" }', '|| { recommended: "9.2(2)" }', '|| { recommended: "9.2.1" }', '|| { recommended: "3.8.0.2" }', '(osVer || "9.12.1")'):
            self.assertNotIn(bad, s)


if __name__ == "__main__": unittest.main()
