"""Windows automation adapter. Only interacts with windows owned by launched process family.
Imported lazily so the web service and its unit tests can run cross-platform."""
import os, sys, time, ctypes, random, re, subprocess
from datetime import datetime
import xml.etree.ElementTree as ET
from pathlib import Path
import psutil
from PIL import Image, ImageGrab

SAFE_NAMES=("搜索","查找","筛选","预览","查看","详情","关于","帮助","统计","推荐","发现","首页","列表","分类","切换",
            "search","find","filter","preview","details","about","help","view","overview","home","discover","browse","tab","statistics","next","previous")
DENY_NAMES=("发送","删除","移除","清空","卸载","支付","购买","转账","退出","关闭","重启","保存","提交","发布","登录","注册","分享","下载","安装","上传","同步","关注","取消关注","确认","同意","授权",
            "send","delete","remove","clear","uninstall","pay","purchase","transfer","quit","exit","close","restart","save","submit","publish","sign in","login","register","share","download","install","upload","sync","confirm","accept","authorize")
FATAL_CODES={0xC0000005:"访问冲突",0xC000001D:"非法指令",0xC0000094:"整数除零",0xC00000FD:"栈溢出",0xC0000374:"堆损坏",0xC0000409:"快速失败 / 安全检查异常",0x80000003:"断点异常",0xE0434352:".NET 未处理异常",0xE06D7363:"C++ 异常"}

def norm(s): return str(s or "").strip().lower()
def contains(s, words): return any(w in norm(s) for w in words)
def safe_control(name, kind):
    return not contains(name,DENY_NAMES) and (contains(name,SAFE_NAMES) or kind in ("TabItem","ScrollBar"))

def classify_exit(code, log):
    number=code & 0xffffffff if code is not None else None
    if number in FATAL_CODES: return ("crash",FATAL_CODES[number],True)
    if code not in (None,0) and ("Traceback (most recent call last)" in log or "Unhandled exception" in log):
        return ("crash","未处理运行时异常",True)
    if code not in (None,0): return ("abnormal","非零退出码（待核实）",False)
    return ("closed","进程正常退出 / 窗口关闭",False)

def crash_dialog_title(title):
    # Exact runtime-generated exception dialog, not generic application message boxes.
    return norm(title)=="unhandled exception in script"

def classify_crash_dialog(title, text):
    if not crash_dialog_title(title): return None
    evidence = contains(text,("failed to execute script", "traceback (most recent call last)", "due to unhandled exception"))
    return {"kind":"crash" if evidence else "abnormal",
            "label":"未处理运行时异常弹窗" if evidence else "疑似运行时异常弹窗",
            "confirmed":evidence,"exit_code":None,"still_alive":True,
            "detail":"目标进程的异常窗口标题："+str(title)+"\n"+(text.strip() if text.strip() else "未能读取弹窗正文；保留窗口证据，待人工核实。")}

def trim_dpi_padding(image, expected_size=None):
    """Remove ONLY verified pure-black right/bottom padding of a target capture.
    A normal dark UI or a single black stripe is retained. Preserve all nonblack pixels.
    expected_size is the DPI-virtualized logical window size, when available.
    """
    bbox=image.convert("RGB").getbbox()
    if not bbox: return image
    w,h=image.size
    left,top,right,bottom=bbox
    # Content must start at the upper-left and leave substantial padding on BOTH axes.
    if left>max(3,w*.025) or top>max(3,h*.025): return image
    if right<w*.40 or bottom<h*.40 or right>w*.92 or bottom>h*.92: return image
    rw,rh=right/w,bottom/h
    if abs(rw-rh)>.045: return image
    if expected_size:
        ew,eh=expected_size
        if (ew<w*.94 and eh<h*.94 and abs(right-ew)<=max(8,w*.025)
                and abs(bottom-eh)<=max(8,h*.025)):
            return image.crop((0,0,min(w,max(right,ew)),min(h,max(bottom,eh))))
    # A strict two-axis isotropic match to common Windows DPI multipliers;
    # the bbox itself proves discarded pixels are exactly black, not hidden UI pixels.
    scales=(1.25,1.5,1.75,2.0,2.25,2.5)
    if any(abs(rw-1/x)<=.026 and abs(rh-1/x)<=.026 for x in scales):
        return image.crop((0,0,right,bottom))
    return image

class WindowsBackend:
    def __init__(self, config, evidence_dir):
        if sys.platform!="win32": raise RuntimeError("真实桌面测试只能在 Windows 交互式桌面运行。")
        import win32gui,win32con,win32process,win32api,win32ui
        import pythoncom
        from pywinauto import Desktop
        self.gui=win32gui; self.con=win32con; self.process_api=win32process; self.api=win32api; self.ui=win32ui
        self.com=pythoncom; self.com.CoInitialize()
        self.desktop=Desktop(backend="uia")
        self.cfg=config; self.dir=Path(evidence_dir); self.exe=Path(config.executable)
        self.started=0; self.proc=None; self.known={}; self.hwnd=None; self.log=None; self.crash_path=None
        self.metric_procs={}; self.visited=set(); self.owned_pids=set(); self.seen_wer=set(); self.last_wer=0; self.known_exes={}
        self.user32=ctypes.windll.user32

    def ancestor(self, hwnd):
        fn=self.user32.GetAncestor
        fn.argtypes=[ctypes.c_void_p,ctypes.c_uint]; fn.restype=ctypes.c_void_p
        return int(fn(hwnd,2) or 0)

    def existing(self):
        target=os.path.normcase(str(self.exe))
        for p in psutil.process_iter(["exe"]):
            try:
                if p.info["exe"] and os.path.normcase(p.info["exe"])==target: return True
            except (psutil.AccessDenied,psutil.NoSuchProcess): pass
        return False

    def launch(self, round_number):
        if self.existing():
            raise RuntimeError("该 EXE 已在运行。为避免误操作既有会话，请先关闭待测软件，再重新开始测试。")
        self.started=time.time(); self.known={}; self.hwnd=None; self.metric_procs={}; self.known_exes={}; self.last_wer=0
        self.log=self.dir/f"round_{round_number:02d}_process.log"
        self.crash_path=self.dir/f"round_{round_number:02d}_exception.log"
        env=os.environ.copy()
        # Example app uses this optional evidence path, commercial software can ignore it.
        env["AUTOTEST_CRASH_LOG"]=str(self.crash_path)
        with self.log.open("wb") as out:
            self.proc=subprocess.Popen([str(self.exe)],cwd=str(self.exe.parent),stdout=out,stderr=subprocess.STDOUT,env=env,shell=False)
        self.known[self.proc.pid]=None; self.owned_pids={self.proc.pid}; self.known_exes[self.proc.pid]=str(self.exe)
        return self.proc.pid

    def pids(self):
        alive=set()
        for pid, expected in list(self.known.items()):
            try:
                p=psutil.Process(pid)
                if expected is not None and abs(p.create_time()-expected)>0.01: continue
                if p.create_time() < self.started-2: continue
                self.known[pid]=p.create_time()
                if p.is_running(): alive.add(pid)
                try: self.known_exes[pid]=p.exe()
                except psutil.Error: pass
                for c in p.children(recursive=True):
                    self.known[c.pid]=c.create_time(); alive.add(c.pid); self.owned_pids.add(c.pid)
                    try: self.known_exes[c.pid]=c.exe()
                    except psutil.Error: pass
            except (psutil.NoSuchProcess,psutil.AccessDenied): pass
        # Recover launchers which spawn a new instance of exactly the selected binary.
        try:
            for p in psutil.process_iter(["exe","create_time"]):
                try:
                    if p.info["exe"] and os.path.normcase(p.info["exe"])==os.path.normcase(str(self.exe)) and p.info["create_time"]>=self.started-1:
                        alive.add(p.pid); self.known[p.pid]=p.info["create_time"]; self.owned_pids.add(p.pid); self.known_exes[p.pid]=p.info["exe"]
                except (psutil.AccessDenied,psutil.NoSuchProcess,TypeError): pass
        except psutil.Error: pass
        return alive

    def window(self):
        pids=self.pids(); found=[]
        def collect(h, _):
            try:
                if not self.gui.IsWindowVisible(h) or self.gui.IsIconic(h): return
                if self.process_api.GetWindowThreadProcessId(h)[1] not in pids: return
                left,top,right,bottom=self.gui.GetWindowRect(h)
                if right-left<120 or bottom-top<80: return
                title=self.gui.GetWindowText(h)
                if not title: return
                found.append((int(h),title,(right-left)*(bottom-top)))
            except Exception: pass
        try: self.gui.EnumWindows(collect,None)
        except Exception: return None
        if not found: self.hwnd=None; return None
        foreground=int(self.gui.GetForegroundWindow())
        found.sort(key=lambda x:(crash_dialog_title(x[1]), x[0]==foreground, x[2]),reverse=True)
        self.hwnd=found[0][0]
        return {"hwnd":self.hwnd,"title":found[0][1]}

    def crash_dialog(self, window):
        """Read a strictly matched runtime exception popup from our target process.
        An alert can keep its process alive and its message loop responsive."""
        if not window or not crash_dialog_title(window.get("title")): return None
        hwnd=window.get("hwnd")
        try:
            if not self.gui.IsWindow(hwnd) or self.process_api.GetWindowThreadProcessId(hwnd)[1] not in self.pids():
                return None
        except Exception:
            return None
        lines=[]; children=[]
        def collect(child, _):
            if len(children)<40: children.append(child)
        try: self.gui.EnumChildWindows(hwnd,collect,None)
        except Exception: pass
        try:
            fn=self.user32.SendMessageTimeoutW
            fn.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_size_t,ctypes.c_ssize_t,ctypes.c_uint,ctypes.c_uint,ctypes.POINTER(ctypes.c_size_t)]
            fn.restype=ctypes.c_void_p
            for child in [hwnd]+children:
                try:
                    result=ctypes.c_size_t(); buf=ctypes.create_unicode_buffer(4096)
                    ok=fn(child,0x000D,len(buf),ctypes.addressof(buf),0x0002|0x0001,120,ctypes.byref(result))
                    value=buf.value.strip() if ok else ""
                    if value and value not in lines: lines.append(value)
                except Exception: pass
        except Exception: pass
        # UIA may expose the message when native WM_GETTEXT cannot.
        if not contains("\n".join(lines),("failed to execute script","traceback (most recent call last)","due to unhandled exception")):
            try:
                root=self.desktop.window(handle=hwnd).wrapper_object()
                for wrapper in root.descendants()[:40]:
                    try:
                        value=(wrapper.window_text() or "").strip()
                        if value and value not in lines: lines.append(value[:4000])
                    except Exception: pass
            except Exception: pass
        return classify_crash_dialog(window["title"],"\n".join(lines)[:12000])

    def stopped(self):
        alive=self.pids()
        code=self.proc.poll() if self.proc else None
        # Optional Windows Application Error (Event ID 1000) evidence; only exact
        # image identity and time/known PID are accepted, never unrelated logs.
        evidence=self.wer_evidence(force=not alive and code is not None)
        if evidence:
            evidence["still_alive"]=bool(alive)
            return evidence
        if alive or code is None: return None
        if code==0 and time.time()-self.started<2: return None
        log=self.read_log()
        kind,label,confirmed=classify_exit(code,log)
        return {"kind":kind,"label":label,"confirmed":confirmed,"exit_code":code,"detail":log or "未获取到应用程序标准错误；退出码为 "+str(code)}

    def wer_evidence(self,force=False):
        if not force and time.monotonic()-self.last_wer<2: return None
        self.last_wer=time.monotonic()
        try:
            import win32evtlog as log
            query=log.EvtQuery("Application",log.EvtQueryChannelPath|log.EvtQueryReverseDirection,
                "*[System[(EventID=1000) and TimeCreated[timediff(@SystemTime) <= 120000]]]")
            records=log.EvtNext(query,12,0,0)
            ns={"e":"http://schemas.microsoft.com/win/2004/08/events/event"}
            for record in records:
                root=ET.fromstring(log.EvtRender(record,log.EvtRenderEventXml))
                provider=root.find("e:System/e:Provider",ns)
                if provider is None or provider.get("Name")!="Application Error": continue
                when=root.find("e:System/e:TimeCreated",ns)
                if when is None: continue
                stamp=datetime.fromisoformat(when.get("SystemTime").replace("Z","+00:00")).timestamp()
                if stamp<self.started-0.5: continue
                ident=root.findtext("e:System/e:EventRecordID",default="",namespaces=ns)
                if ident in self.seen_wer: continue
                fields={x.get("Name"):x.text or "" for x in root.findall("e:EventData/e:Data",ns)}
                pidtext=fields.get("ProcessId","")
                try: pid=int(pidtext,0) if pidtext else None
                except ValueError: pid=None
                ap=fields.get("AppPath","")
                if not ap: continue
                target=os.path.normcase(str(self.exe)); candidate=os.path.normcase(ap)
                tracked=os.path.normcase(self.known_exes.get(pid,""))
                if not (candidate==target and (pid is None or pid in self.owned_pids) or (tracked and candidate==tracked)): continue
                self.seen_wer.add(ident)
                detail="Windows Application Error · Event ID 1000 · Record "+ident+"\n"+"\n".join(f"{k}: {v}" for k,v in fields.items() if k)
                return {"kind":"crash","label":"Windows Application Error · "+fields.get("ExceptionCode","异常"),"confirmed":True,"exit_code":None,"detail":detail}
        except Exception:
            # Event log permissions / missing records do not prove a healthy process.
            return None
        return None

    def read_log(self):
        chunks=[]
        for p in (self.crash_path,self.log):
            if p and p.exists():
                try:
                    with p.open("rb") as f:
                        f.seek(max(0,p.stat().st_size-12000)); chunks.append(f.read().decode("utf-8","replace"))
                except OSError: pass
        return "\n".join(chunks).strip()

    def responsivity(self, hwnd):
        if not hwnd or not self.gui.IsWindow(hwnd): return None
        # WM_NULL with timeout probes the target message loop without sending an application action.
        result=ctypes.c_size_t()
        try:
            fn=self.user32.SendMessageTimeoutW
            fn.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_size_t,ctypes.c_ssize_t,ctypes.c_uint,ctypes.c_uint,ctypes.POINTER(ctypes.c_size_t)]
            fn.restype=ctypes.c_void_p
            return bool(fn(hwnd,0,0,0,0x0002|0x0001,500,ctypes.byref(result)))
        except Exception: return None

    def emergency_stop(self):
        try: return all(self.api.GetAsyncKeyState(k)&0x8000 for k in (0x11,0x10,0x7B)) # Ctrl Shift F12
        except Exception: return False

    def metrics(self):
        cpu=[]; mem=0; count=0
        for pid in self.pids():
            try:
                p=self.metric_procs.get(pid)
                if p is None:
                    p=psutil.Process(pid); p.cpu_percent(None); self.metric_procs[pid]=p
                else: cpu.append(p.cpu_percent(None))
                mem+=p.memory_info().rss; count+=1
            except (psutil.NoSuchProcess,psutil.AccessDenied): pass
        return {"cpu":round(sum(cpu)/(psutil.cpu_count() or 1),2) if cpu else None,
                "memory":round(mem/1024**2,1) if count else None,"processes":count}

    def logical_window_size(self, hwnd):
        """Read the native window's logical bounds in its DPI-awareness context.
        The original automation thread context is restored even on failure."""
        old=None; setter=None
        try:
            getter=self.user32.GetWindowDpiAwarenessContext
            getter.argtypes=[ctypes.c_void_p]; getter.restype=ctypes.c_void_p
            setter=self.user32.SetThreadDpiAwarenessContext
            setter.argtypes=[ctypes.c_void_p]; setter.restype=ctypes.c_void_p
            ctx=getter(hwnd)
            if not ctx: return None
            old=setter(ctx)
            if not old: return None
            l,t,r,b=self.gui.GetWindowRect(hwnd)
            return (r-l,b-t)
        except Exception: return None
        finally:
            if old and setter:
                try: setter(old)
                except Exception: pass

    def capture(self, hwnd, filename):
        if not hwnd or not self.gui.IsWindow(hwnd): return None
        path=self.dir/filename
        # Prefer target-only PrintWindow. Never silently use a full desktop screenshot.
        dc=memdc=bmp=hdc=None
        try:
            l,t,r,b=self.gui.GetWindowRect(hwnd); w,h=r-l,b-t
            if not (20<w<10000 and 20<h<10000): return None
            hdc=self.gui.GetWindowDC(hwnd); dc=self.ui.CreateDCFromHandle(hdc); memdc=dc.CreateCompatibleDC()
            bmp=self.ui.CreateBitmap(); bmp.CreateCompatibleBitmap(dc,w,h); memdc.SelectObject(bmp)
            fn=self.user32.PrintWindow
            fn.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint]; fn.restype=ctypes.c_int
            ok=fn(hwnd,memdc.GetSafeHdc(),2)
            if ok:
                img=Image.frombuffer("RGB",(w,h),bmp.GetBitmapBits(True),"raw","BGRX",0,1)
                if img.getextrema() not in (((0,0),(0,0),(0,0)),((255,255),(255,255),(255,255))):
                    # PrintWindow can render a DPI-unaware app into a bitmap larger
                    # than its logical window, leaving unused black right/bottom pixels.
                    img=trim_dpi_padding(img,self.logical_window_size(hwnd))
                    img.thumbnail((1440,1000)); img.save(path); return path.name
        except Exception: pass
        finally:
            try:
                if memdc: memdc.DeleteDC()
                if bmp: self.gui.DeleteObject(bmp.GetHandle())
                if dc: dc.DeleteDC()
                if hdc: self.gui.ReleaseDC(hwnd,hdc)
            except Exception: pass
        # Fallback only if target is foreground and all sampled visible points belong to it.
        try:
            if self.gui.GetForegroundWindow()!=hwnd: return None
            l,t,r,b=self.gui.GetWindowRect(hwnd)
            if r-l<20 or b-t<20: return None
            for x,y in ((l+5,t+5),(r-5,b-5),(l+5,b-5),(r-5,t+5),((l+r)//2,(t+b)//2)):
                if self.ancestor(self.gui.WindowFromPoint((x,y)))!=hwnd: return None
            img=ImageGrab.grab(bbox=(l,t,r,b),all_screens=True)
            img.thumbnail((1440,1000)); img.save(path); return path.name
        except Exception: return None

    def choices(self, hwnd):
        controls=[]
        try:
            root=self.desktop.window(handle=hwnd).wrapper_object()
            for wrapper in root.descendants():
                try:
                    name=wrapper.element_info.name or ""; kind=wrapper.element_info.control_type
                    if kind not in ("Button","TabItem","Hyperlink","ListItem","TreeItem","MenuItem","Edit","ScrollBar"): continue
                    if not wrapper.is_visible() or not wrapper.is_enabled() or not safe_control(name,kind): continue
                    rect=wrapper.rectangle()
                    if rect.width()<4 or rect.height()<4: continue
                    aid=wrapper.element_info.automation_id or ""
                    key=f"{kind}|{aid}|{name}|{rect.left},{rect.top}"
                    if kind=="Edit" and (not self.cfg.allow_text or not contains(name,("搜索","查找","筛选","search","find","filter"))): continue
                    op="input" if kind=="Edit" else "scroll" if kind=="ScrollBar" else "click"
                    entry={"wrapper":wrapper,"name":name or kind,"kind":kind,"key":key,"op":op,"rect":[rect.left,rect.top,rect.right,rect.bottom]}
                    if kind=="Button":
                        try:
                            child=int(wrapper.element_info.handle or 0)
                            if child and self.gui.GetClassName(child).lower()=="button" and self.ancestor(child)==hwnd:
                                entry["native_handle"]=child
                        except Exception: pass
                    controls.append(entry)
                except Exception: continue
        except Exception: pass
        # Standard Win32 Button fallback: useful for native controls whose UIA provider
        # omits InvokePattern or cannot be enumerated. Never bypass the name policy.
        if not controls:
            def collect(child, _):
                try:
                    if self.gui.GetClassName(child).lower() != "button" or not self.gui.IsWindowEnabled(child) or not self.gui.IsWindowVisible(child): return
                    name=self.gui.GetWindowText(child)
                    if not safe_control(name,"Button"): return
                    rect=list(self.gui.GetWindowRect(child))
                    controls.append({"native_handle":int(child),"name":name,"kind":"Button","key":"Win32|"+name+"|"+str(rect[:2]),"op":"click","rect":rect})
                except Exception: pass
            try: self.gui.EnumChildWindows(hwnd,collect,None)
            except Exception: pass
        return controls

    def _pick_type(self, rng, available):
        weights={"click":self.cfg.click_weight,"input":self.cfg.input_weight,"scroll":self.cfg.scroll_weight}
        choices=[a for a in available if weights.get(a,0)>0]
        return rng.choices(choices,weights=[weights[a] for a in choices],k=1)[0] if choices else None

    def choose(self, hwnd, rng):
        controls=self.choices(hwnd) if self.cfg.strategy!="random" else []
        if controls:
            op=self._pick_type(rng,sorted(set(c["op"] for c in controls)))
            pool=[c for c in controls if c["op"]==op]
            if pool:
                fresh=[c for c in pool if c["key"] not in self.visited]
                choice=rng.choice(fresh or pool)
                return {**choice,"method":"Win32" if "native_handle" in choice else "UIA"}
        # Coordinate exploration is explicitly enabled only; no global key injection.
        if self.cfg.allow_coordinates and self.cfg.strategy!="smart":
            action=self._pick_type(rng,["click","scroll"])
            if action:
                return {"method":"coordinate","op":action,"name":"目标窗口客户区","key":"coordinate:"+action}
        return {"method":"observe","op":"observe","name":"未找到允许的可交互控件","key":"observe"}

    def execute(self, hwnd, action, rng):
        method=action["method"]; op=action["op"]
        if method=="observe": return {"status":"skipped","detail":"未识别到符合安全规则的控件；本事件仅监测窗口。"}
        if not self.gui.IsWindow(hwnd) or self.process_api.GetWindowThreadProcessId(hwnd)[1] not in self.pids():
            return {"status":"failed","detail":"目标窗口已变化，未执行操作。"}
        try:
            if method=="Win32":
                child=action["native_handle"]
                if not self.gui.IsWindow(child) or not self.gui.IsWindowEnabled(child) or self.ancestor(child)!=hwnd:
                    return {"status":"failed","detail":"原生按钮已失效。"}
                result=ctypes.c_size_t()
                fn=self.user32.SendMessageTimeoutW
                fn.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_size_t,ctypes.c_ssize_t,ctypes.c_uint,ctypes.c_uint,ctypes.POINTER(ctypes.c_size_t)]
                fn.restype=ctypes.c_void_p
                ok=fn(child,0x00F5,0,0,0x0002|0x0001,1500,ctypes.byref(result)) # BM_CLICK
                return {"status":"ok" if ok else "failed","detail":"Win32 原生按钮点击" if ok else "原生按钮调用未返回；等待异常检测。"}
            if method=="UIA":
                w=action["wrapper"]
                if not w.is_enabled() or not w.is_visible(): return {"status":"failed","detail":"目标控件已失效或不可用。"}
                if op=="input":
                    value=rng.choice(["test","AutoTest","0","边界测试","1234567890"])
                    w.set_edit_text(value)
                    return {"status":"ok","detail":"已设置允许的搜索/筛选输入框（未按回车）","value":value}
                if op=="scroll":
                    try: w.iface_scroll.Scroll(2,4) # no horizontal, small increment vertical
                    except Exception: return {"status":"skipped","detail":"控件不支持 UIA ScrollPattern。"}
                elif action["kind"]=="TabItem":
                    w.select()
                else:
                    try: w.invoke()
                    except Exception:
                        # SelectionItem is safe for tabs/list items, avoid blind screen clicks fallback.
                        if action["kind"] in ("ListItem","TreeItem"): w.select()
                        else: return {"status":"failed","detail":"该控件未提供可用的 UIA InvokePattern。"}
                return {"status":"ok","detail":"UIA 操作已执行"}
            # Coordinate constrained to current foreground window and actual owner at point.
            if self.gui.GetForegroundWindow()!=hwnd:
                try: self.gui.SetForegroundWindow(hwnd); time.sleep(0.15)
                except Exception: pass
            if self.gui.GetForegroundWindow()!=hwnd: return {"status":"skipped","detail":"目标窗口不在前台，已取消坐标注入。"}
            l,t,r,b=self.gui.GetClientRect(hwnd)
            x0,y0=self.gui.ClientToScreen(hwnd,(l,t)); x1,y1=self.gui.ClientToScreen(hwnd,(r,b))
            if x1-x0<60 or y1-y0<60: return {"status":"skipped","detail":"客户区尺寸过小。"}
            x=rng.randint(x0+15,x1-15); y=rng.randint(y0+15,y1-15)
            if self.ancestor(self.gui.WindowFromPoint((x,y)))!=hwnd:
                return {"status":"skipped","detail":"目标位置被其他窗口遮挡。"}
            action["coordinates"]=[x,y]
            self.api.SetCursorPos((x,y))
            if self.gui.GetForegroundWindow()!=hwnd or self.ancestor(self.gui.WindowFromPoint((x,y)))!=hwnd:
                return {"status":"skipped","detail":"交互前目标窗口已改变，取消坐标注入。"}
            if op=="click":
                self.api.mouse_event(self.con.MOUSEEVENTF_LEFTDOWN,0,0,0,0); self.api.mouse_event(self.con.MOUSEEVENTF_LEFTUP,0,0,0,0)
            else: self.api.mouse_event(self.con.MOUSEEVENTF_WHEEL,0,0,rng.choice([-120,120]),0)
            return {"status":"ok","detail":"已在目标窗口客户区执行坐标操作"}
        except Exception as exc:
            return {"status":"failed","detail":f"自动化调用失败：{type(exc).__name__}: {str(exc)[:400]}"}
        finally:
            if method in ("UIA","Win32"): self.visited.add(action["key"])

    def close(self):
        # Never terminate user software on normal completion or stop.
        self.com.CoUninitialize()
