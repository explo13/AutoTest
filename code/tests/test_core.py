"""Cross-platform unit tests. Fake adapter exists ONLY in this test file;
production API refuses real runs outside Windows."""
import tempfile
import time
import unittest
import json
import zipfile
from pathlib import Path
from autotest.config import TestConfig,scan_directory
from autotest.store import Store
from autotest.runner import Manager
from autotest.windows_backend import classify_exit,safe_control,classify_crash_dialog,trim_dpi_padding
from PIL import Image, ImageDraw
from autotest.report import report_data,make_zip

class FixtureBackend:
    """Deterministic test double to exercise lifecycle, not a desktop test result."""
    mode="normal"
    def __init__(self,cfg,dir):
        self.cfg=cfg; self.dir=dir; self.dead=False; self.n=0
    def launch(self,round_number):
        self.dead=False; return 123
    def window(self):
        return None if self.dead else {"hwnd":123,"title":"Unhandled exception in script" if self.mode=="startup_dialog" or (self.mode=="action_dialog" and self.n>0) else "unit test"}
    def crash_dialog(self,window):
        return classify_crash_dialog(window["title"],"Failed to execute script due to unhandled exception")
    def stopped(self):
        if not self.dead: return None
        if self.mode=="crash":
            return {"kind":"crash","label":"未处理运行时异常","confirmed":True,"exit_code":1,"detail":"Traceback (most recent call last)\nZeroDivisionError: division by zero"}
        return {"kind":"closed","label":"正常退出","confirmed":False,"exit_code":0,"detail":""}
    def responsivity(self,hwnd): return True
    def emergency_stop(self): return False
    def metrics(self): return {"cpu":1.1,"memory":20.0,"processes":1}
    def capture(self,hwnd,name):
        return None
    def choose(self,hwnd,rng): return {"method":"UIA","op":"click","name":"查看","key":"view"}
    def execute(self,hwnd,action,rng):
        self.n+=1
        if self.mode=="skipped": return {"status":"skipped","detail":"no accessible controls"}
        if self.mode in ("crash","closed"): self.dead=True
        return {"status":"ok","detail":"unit test call"}
    def close(self): pass

class TestCore(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        (self.root/"Demo.exe").write_bytes(b"test fixture, never executed")
        (self.root/"uninstall.exe").write_bytes(b"")
        self.store=Store(self.root/"data")
    def tearDown(self): self.tmp.cleanup()
    def cfg(self,**kwargs):
        base=dict(directory=str(self.root),executable=str(self.root/"Demo.exe"),rounds=2,max_actions=2,interval=.5,seed=7,trusted=True)
        base.update(kwargs);return TestConfig(**base)
    def run_task(self,mode,cfg=None):
        backend=type("Fixture",(FixtureBackend,),{"mode":mode})
        m=Manager(self.store,backend_factory=backend)
        run=m.start(cfg or self.cfg())
        m.worker.join(12)
        self.assertFalse(m.worker.is_alive())
        return self.store.get(run["id"])
    def test_scan(self):
        c=scan_directory(self.root)
        self.assertEqual(c[0]["name"],"Demo.exe");self.assertFalse(c[0]["helper"])
        self.assertTrue(c[1]["helper"])
    def test_config(self):
        with self.assertRaises(ValueError):self.cfg(click_weight=99)
        with self.assertRaises(ValueError):self.cfg(trusted=False)
        with self.assertRaises(ValueError):self.cfg(strategy="random")
    def test_classification(self):
        self.assertEqual(classify_exit(0,"")[0],"closed")
        self.assertEqual(classify_exit(1,"")[0],"abnormal")
        self.assertEqual(classify_exit(-1073741819,"")[0],"crash")
        self.assertTrue(classify_exit(1,"Traceback (most recent call last)")[2])
        self.assertFalse(safe_control("删除搜索记录","Button"))
        self.assertTrue(safe_control("生成统计预览","Button"))
    def test_normal(self):
        r=self.run_task("normal")
        self.assertEqual(r["status"],"completed");self.assertEqual(r["attempted"],4)
        self.assertEqual(r["ok"],4);self.assertEqual(r["confirmed"],0)
        self.assertEqual(r["rounds_finished"],2);self.assertEqual(len(self.store.issues(r["id"])),0)
        self.assertGreater(len(self.store.samples(r["id"])),0)
    def test_crash_and_dedupe(self):
        r=self.run_task("crash")
        self.assertEqual(r["status"],"completed");self.assertEqual(r["crash_occurrences"],2)
        self.assertEqual(r["confirmed"],1);self.assertEqual(r["attempted"],2)
        issue=self.store.issues(r["id"])[0];self.assertEqual(issue["count"],2)
        data=report_data(self.store,r["id"])
        with make_zip(self.store,r["id"],data) as stream, zipfile.ZipFile(stream) as z:
            self.assertIn("report.html",z.namelist());self.assertIn("report.json",z.namelist())
            self.assertEqual(json.loads(z.read("report.json"))["issues"][0]["count"],2)
    def test_normal_close_not_bug(self):
        r=self.run_task("closed")
        self.assertEqual(r["confirmed"],0);self.assertEqual(r["suspected"],0)

    def test_dialog_classification(self):
        self.assertIsNone(classify_crash_dialog("Normal window","traceback (most recent call last)"))
        self.assertFalse(classify_crash_dialog("Unhandled exception in script","")["confirmed"])
        self.assertTrue(classify_crash_dialog("Unhandled exception in script","Failed to execute script due to unhandled exception")["confirmed"])
    def test_startup_dialog(self):
        r=self.run_task("startup_dialog")
        self.assertEqual(r["status"],"error");self.assertEqual(r["attempted"],0)
        self.assertEqual(r["confirmed"],1);self.assertEqual(r["responsive"],None)
    def test_action_dialog(self):
        r=self.run_task("action_dialog")
        self.assertEqual(r["status"],"error");self.assertEqual(r["attempted"],1)
        self.assertEqual(r["crash_occurrences"],1)
    def test_dpi_padding(self):
        img=Image.new("RGB",(900,600),"black")
        draw=ImageDraw.Draw(img);draw.rectangle((0,0,599,399),fill="white")
        fixed=trim_dpi_padding(img,(600,400))
        self.assertEqual(fixed.size,(600,400))
        self.assertEqual(fixed.getpixel((599,399)),(255,255,255))
        self.assertEqual(img.size,(900,600))
    def test_dpi_padding_keeps_ordinary_dark_regions(self):
        img=Image.new("RGB",(900,600),"black")
        ImageDraw.Draw(img).rectangle((0,0,899,399),fill="white")
        self.assertEqual(trim_dpi_padding(img).size,img.size) # only bottom stripe
        dark=Image.new("RGB",(900,600),(16,16,16))
        self.assertEqual(trim_dpi_padding(dark).size,dark.size)
        img2=Image.new("RGB",(900,600),"black")
        ImageDraw.Draw(img2).rectangle((120,100,599,399),fill="white")
        self.assertEqual(trim_dpi_padding(img2).size,img2.size) # not anchored top-left
    def test_all_skipped_not_completed(self):
        r=self.run_task("skipped",self.cfg(rounds=1,max_actions=1))
        self.assertEqual(r["status"],"error");self.assertEqual(r["skipped"],1)

if __name__=="__main__":unittest.main()
