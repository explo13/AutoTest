"""Task lifecycle, reproducible action selection and evidence collection."""
import hashlib
import random
import re
import threading
import time
import uuid
from pathlib import Path
from .store import now
from .windows_backend import WindowsBackend

class Manager:
    def __init__(self, store, backend_factory=WindowsBackend):
        self.store=store
        self.backend_factory=backend_factory
        self.lock=threading.Lock()
        self.active=None
        self.worker=None
        self.stop_flag=threading.Event()
        self.pause_flag=threading.Event()

    def start(self, config):
        with self.lock:
            if self.worker and self.worker.is_alive(): raise RuntimeError("已有测试任务运行，请先停止或等待完成。")
            self.stop_flag.clear(); self.pause_flag.clear()
            run={"id":uuid.uuid4().hex[:12],"created":now(),"ended":None,"status":"starting",
                 "target":Path(config.executable).name,"config":config.model_dump(),"message":"正在启动目标软件…",
                 "round":0,"rounds_finished":0,"attempted":0,"ok":0,"failed":0,"skipped":0,
                 "confirmed":0,"suspected":0,"crash_occurrences":0,"issue_occurrences":0,
                 "total":config.rounds*config.max_actions,"events":0,"elapsed":0,
                 "controls":0,"window":None,"responsive":None,"latest_screenshot":None,
                 "cpu":None,"memory":None,"processes":0,"action_counts":{"click":0,"input":0,"scroll":0,"observe":0}}
            self.store.save_run(run); self.active=run["id"]
            self.worker=threading.Thread(target=self._work,args=(run,config),daemon=True,name="desktop-worker")
            self.worker.start()
            return run

    def command(self, runid, command):
        with self.lock:
            if self.active!=runid or not self.worker or not self.worker.is_alive(): raise RuntimeError("此任务不在运行中。")
            if command=="stop": self.stop_flag.set(); self.pause_flag.clear()
            elif command=="pause": self.pause_flag.set()
            elif command=="resume": self.pause_flag.clear()
            else: raise ValueError("不支持的控制操作。")

    def _work(self, run, cfg):
        start=time.monotonic(); rid=run["id"]; backend=None; rng=random.Random(cfg.seed)
        seq=0; sample_seq=0; explored=set(); last_sample=0
        evidence=self.store.evidence_dir(rid)
        def save(**changes):
            run.update(changes); run["elapsed"]=round(time.monotonic()-start,1); self.store.save_run(run)
        def event(kind, action, result, detail="", **extra):
            nonlocal seq
            seq+=1
            item={"seq":seq,"time":now(),"elapsed":round(time.monotonic()-start,1),"round":run["round"],
                  "kind":kind,"action":action,"status":result,"detail":detail,**extra}
            self.store.add_event(rid,item)
            run["events"]=seq
            if item.get("after"): run["latest_screenshot"]=item["after"]
            elif item.get("before"): run["latest_screenshot"]=item["before"]
            save()
            return item
        def sample(force=False):
            nonlocal sample_seq,last_sample
            if not backend: return
            t=time.monotonic()
            if not force and t-last_sample<0.7: return
            m=backend.metrics()
            sample_seq+=1; last_sample=t
            self.store.add_sample(rid,{"seq":sample_seq,"elapsed":round(t-start,1),"time":now(),**m})
            save(**m)
        def halted():
            if backend and backend.emergency_stop(): self.stop_flag.set()
            return self.stop_flag.is_set()
        def wait(seconds, allow_pause=True):
            until=time.monotonic()+seconds
            while time.monotonic()<until:
                if halted(): return False
                if allow_pause and self.pause_flag.is_set():
                    if run["status"]!="paused": save(status="paused",message="已暂停测试")
                    while self.pause_flag.is_set() and not halted(): time.sleep(0.15)
                    if halted(): return False
                    save(status="running",message="已恢复测试")
                time.sleep(min(0.1,max(0,until-time.monotonic())))
            return not halted()
        def issue(error, ev, before=None, after=None):
            detail=error.get("detail","")
            tail=detail.strip().splitlines()[-1] if detail.strip() else error["label"]
            key=re.sub(r"0x[0-9a-fA-F]+","0x?",tail)
            signature=hashlib.sha256((error["kind"]+"|"+error["label"]+"|"+str(error.get("exit_code"))+"|"+key).encode()).hexdigest()[:20]
            self.store.add_issue(rid,signature,{"time":now(),"round":run["round"],"event_seq":ev["seq"],
                "category":error["kind"],"title":error["label"],"confirmed":error["confirmed"],
                "exit_code":error.get("exit_code"),"detail":detail,"target":ev.get("target"),
                "action":ev["action"],"value":ev.get("value"),"before":before,"after":after})
            run["issue_occurrences"]+=1
            if error["confirmed"]: run["crash_occurrences"]+=1
            issues=self.store.issues(rid)
            save(confirmed=sum(i["confirmed"] for i in issues), suspected=sum(not i["confirmed"] for i in issues))
        def stop_for_dialog(w):
            fail=backend.crash_dialog(w)
            if not fail: return False
            snap=None
            if cfg.screenshots and backend.responsivity(w["hwnd"]) is True:
                snap=backend.capture(w["hwnd"],f"e{seq+1:05d}_exception.png")
            ev=event("monitor","运行时异常弹窗检测",fail["kind"],fail["detail"],
                     target=w["title"],before=run.get("latest_screenshot"),after=snap)
            issue(fail,ev,ev.get("before"),snap)
            save(status="error",window=w["title"],responsive=None,message="检测到运行时异常弹窗，停止自动操作并保留现场。")
            return True
        def check_exit():
            fail=backend.stopped()
            if not fail: return False
            # A zero exit is not evidence of a bug; abnormal codes are investigated rather than overclaimed.
            ev=event("monitor","进程状态检查","closed" if fail["kind"]=="closed" else fail["kind"],fail["label"],before=run.get("latest_screenshot"),target=run["window"])
            if fail["kind"]!="closed": issue(fail,ev,ev.get("before"))
            save(window=None,responsive=None,processes=0,cpu=None,memory=None)
            if fail.get("still_alive"):
                raise RuntimeError("已获取匹配的 Windows 崩溃事件，目标进程仍存在，停止以保留现场。")
            return True
        try:
            backend=self.backend_factory(cfg,evidence)
            save(status="running")
            launched=False
            for round_no in range(1,cfg.rounds+1):
                if halted(): break
                save(round=round_no,message=f"准备第 {round_no} 轮")
                if not launched:
                    pid=backend.launch(round_no); launched=True
                    event("lifecycle","启动软件","ok",f"启动进程 PID {pid}")
                    w=None; startup=time.monotonic()
                    while time.monotonic()-startup<25 and not halted():
                        if check_exit(): launched=False; break
                        w=backend.window()
                        if w: break
                        sample(); wait(0.5)
                    if halted(): break
                    if not launched:
                        save(rounds_finished=round_no)
                        continue
                    if not w:
                        event("monitor","寻找窗口","failed","25 秒内未找到目标可见窗口，可能启动器跳转、无 GUI 或权限不同。")
                        save(status="error",message="未识别可操作窗口。请使用独立 EXE，关闭已有实例并确认软件正常启动。"); return
                    if stop_for_dialog(w): return
                    save(window=w["title"],responsive=backend.responsivity(w["hwnd"]),message=f"第 {round_no} 轮测试中")
                    if cfg.screenshots:
                        snap=backend.capture(w["hwnd"],f"r{round_no:02d}_start.png")
                        if snap: save(latest_screenshot=snap)
                else:
                    event("lifecycle","开始新一轮","ok","沿用当前测试会话；不清除用户数据。")
                for planned in range(cfg.max_actions):
                    if not wait(0.1): break
                    if check_exit(): launched=False; break
                    w=backend.window()
                    if not w:
                        # Avoid immediately declaring a crash on a transient window switch.
                        wait(1)
                        if check_exit(): launched=False; break
                        w=backend.window()
                    if not w:
                        event("monitor","窗口检查","failed","目标进程仍存在，但没有可见目标窗口；停止自动操作。")
                        save(status="error",message="目标窗口不可见，测试已安全停止。"); return
                    if stop_for_dialog(w): return
                    hwnd=w["hwnd"]
                    responsive=backend.responsivity(hwnd)
                    save(window=w["title"],responsive=responsive)
                    if responsive is False:
                        t=time.monotonic()
                        while time.monotonic()-t<cfg.hang_timeout and not halted():
                            if check_exit(): launched=False; break
                            if backend.responsivity(hwnd) is True: responsive=True; break
                            sample(); wait(0.3)
                        if not launched or halted(): break
                        if responsive is False:
                            ev=event("monitor","窗口响应检测","hang",f"目标窗口持续至少 {cfg.hang_timeout} 秒未响应 WM_NULL 探测。",before=run.get("latest_screenshot"),target=w["title"])
                            issue({"kind":"hang","label":"持续无响应（疑似缺陷）","confirmed":False,"detail":ev["detail"]},ev,ev.get("before"))
                            save(status="error",message="检测到持续无响应，已停止操作，保留目标现场。"); return
                    if halted(): break
                    sample()
                    action=backend.choose(hwnd,rng)
                    # Snapshot immediately before actual action. Keep last pre-crash evidence even if post-crash window is gone.
                    before=backend.capture(hwnd,f"e{seq+1:05d}_before.png") if cfg.screenshots and responsive is True else None
                    result=backend.execute(hwnd,action,rng)
                    run["attempted"]+=1
                    kind=result["status"]; run[kind if kind in ("ok","failed","skipped") else "failed"]+=1
                    run["action_counts"][action["op"]]=run["action_counts"].get(action["op"],0)+1
                    if action["method"] in ("UIA","Win32"): explored.add(action["key"])
                    save(controls=len(explored),message=f"第 {round_no} 轮 · 操作 {planned+1}/{cfg.max_actions}")
                    wait(cfg.interval,allow_pause=False)
                    fail=backend.stopped()
                    after=None; nextw=None
                    if not fail:
                        nextw=backend.window()
                        if nextw: fail=backend.crash_dialog(nextw)
                        if cfg.screenshots and nextw and backend.responsivity(nextw["hwnd"]) is True:
                            after=backend.capture(nextw["hwnd"],f"e{seq+1:05d}_after.png")
                    ev=event("action",action["op"],kind,result["detail"],target=action["name"],method=action["method"],control_type=action.get("kind"),coordinates=action.get("coordinates"),rect=action.get("rect"),value=result.get("value"),before=before,after=after)
                    if fail:
                        if fail["kind"]!="closed":
                            event("monitor","崩溃检测",fail["kind"],fail["label"],target=w["title"],before=before,after=after,related_event=ev["seq"])
                            issue(fail,ev,before,after)
                        else: event("monitor","进程正常退出","closed",fail["label"],related_event=ev["seq"])
                        if fail.get("still_alive"):
                            save(status="error",window=nextw["title"] if nextw else w["title"],responsive=None,message="已记录异常证据；目标进程仍存在，保留现场。"); return
                        launched=False; save(window=None,responsive=None,processes=0,cpu=None,memory=None); break
                    sample()
                    if halted(): break
                if halted(): break
                save(rounds_finished=round_no)
            if halted():
                event("lifecycle","停止测试","closed","用户停止（包括 Ctrl+Shift+F12 紧急停止）。目标软件保留。")
                save(status="stopped",message="测试已停止，已保存执行记录。")
            else:
                if run["attempted"]>0 and run["skipped"]==run["attempted"] and not run["issue_occurrences"]:
                    event("lifecycle","测试结束","failed","全部计划事件均被跳过，未完成实际界面交互。")
                    save(status="error",message="测试未有效执行：所有操作均跳过。请查看事件原因，调整控制策略或目标应用。")
                else:
                    event("lifecycle","测试结束","ok","测试轮次结束；目标软件保留，不强制关闭。")
                    save(status="completed",message="测试已完成；请查看实际执行、错误与跳过情况。")
        except Exception as exc:
            event("lifecycle","平台执行异常","failed",f"{type(exc).__name__}: {str(exc)[:600]}")
            save(status="error",message=str(exc)[:600])
        finally:
            if backend:
                try: backend.close()
                except Exception: pass
            save(ended=now())
            with self.lock:
                if self.active==rid: self.active=None
