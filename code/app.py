"""Local web entry point. Run: python code/app.py"""
import os, sys, re, json, time, webbrowser, threading
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from autotest.config import TestConfig, scan_directory
from autotest.store import Store
from autotest.runner import Manager
from autotest.report import report_data, make_zip

BASE=Path(__file__).resolve().parent
store=Store(Path(os.environ.get("AUTOTEST_DATA",str(BASE/"data"))))
manager=Manager(store)
app=FastAPI(title="AutoTest",docs_url=None,redoc_url=None,openapi_url=None)
app.mount("/static",StaticFiles(directory=BASE/"static"),name="static")

@app.middleware("http")
async def local_browser_only(request:Request,call_next):
    host=request.headers.get("host","").split(":")[0].lower()
    # Resist public host / DNS-rebinding and cross-origin POST from arbitrary web pages.
    if host not in ("127.0.0.1","localhost","testserver"):
        return JSONResponse({"detail":"仅允许本地访问。"},403)
    if request.method=="POST":
        if request.headers.get("x-autotest-client")!="local":
            return JSONResponse({"detail":"仅允许 AutoTest 网页发起本地操作。"},403)
        origin=request.headers.get("origin")
        if origin and origin not in (f"http://{request.headers.get('host')}","http://testserver"):
            return JSONResponse({"detail":"禁止跨站请求。"},403)
    result=await call_next(request)
    result.headers["Cache-Control"]="no-store"
    result.headers["X-Content-Type-Options"]="nosniff"
    return result

@app.get("/")
def index(): return FileResponse(BASE/"static/index.html")

class Folder(BaseModel):
    directory:str

@app.get("/api/health")
def health():
    return {"platform":sys.platform,"windows":sys.platform=="win32","version":"1.0.0","active":manager.active}

@app.post("/api/scan")
def scan(req:Folder):
    try: return {"candidates":scan_directory(req.directory)}
    except ValueError as exc: raise HTTPException(400,str(exc))

@app.post("/api/pick-folder")
def pick_folder():
    if sys.platform!="win32": raise HTTPException(400,"目录选择器仅支持本地 Windows。请直接输入路径。")
    try:
        import tkinter as tk
        from tkinter import filedialog
        root=tk.Tk(); root.withdraw(); root.attributes("-topmost",True)
        try: path=filedialog.askdirectory(parent=root,title="选择待测软件所在目录",mustexist=True)
        finally: root.destroy()
        return {"directory":path}
    except Exception as exc: raise HTTPException(400,"目录选择器无法打开，请直接填写绝对路径。"+str(exc))

@app.post("/api/runs")
def start(config:TestConfig):
    if sys.platform!="win32": raise HTTPException(400,"真实桌面测试需要 Windows；当前仅能检查网页与报告功能。")
    try: return manager.start(config)
    except RuntimeError as exc: raise HTTPException(409,str(exc))

@app.get("/api/runs")
def runs(): return {"runs":store.list_runs()}

def require(rid):
    if not re.fullmatch(r"[0-9a-f]{12}",rid) or not (run:=store.get(rid)): raise HTTPException(404,"任务不存在。")
    return run

@app.get("/api/runs/{rid}")
def details(rid:str):
    return {"run":require(rid),"events":store.events(rid,80),"metrics":store.samples(rid,180),"issues":store.issues(rid)}

@app.get("/api/runs/{rid}/events")
def events(rid:str):
    require(rid); return {"events":store.events(rid)}

@app.post("/api/runs/{rid}/{command}")
def command(rid:str,command:str):
    require(rid)
    try: manager.command(rid,command); return {"ok":True}
    except (ValueError,RuntimeError) as exc: raise HTTPException(400,str(exc))

@app.get("/api/runs/{rid}/evidence/{name}")
def evidence(rid:str,name:str):
    require(rid)
    if not re.fullmatch(r"[A-Za-z0-9_]+\.png",name): raise HTTPException(404)
    path=store.root/"evidence"/rid/name
    if not path.is_file(): raise HTTPException(404)
    return FileResponse(path,media_type="image/png")

@app.get("/api/runs/{rid}/report.json")
def json_report(rid:str):
    require(rid); data=report_data(store,rid)
    return Response(json.dumps(data,ensure_ascii=False,indent=2),media_type="application/json",headers={"Content-Disposition":f'attachment; filename="AutoTest-{rid}.json"'})

@app.get("/api/runs/{rid}/report.zip")
def zipped_report(rid:str):
    run=require(rid)
    if run["status"] in ("starting","running","paused","stopping"):
        raise HTTPException(409,"请先结束测试，再导出完整证据包。")
    def chunks():
        with make_zip(store,rid,report_data(store,rid)) as stream:
            while block:=stream.read(1024*1024):
                yield block
    return StreamingResponse(chunks(),media_type="application/zip",headers={"Content-Disposition":f'attachment; filename="AutoTest-{rid}.zip"'})

if __name__=="__main__":
    import uvicorn
    port=int(os.environ.get("AUTOTEST_PORT","5000"))
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0,lambda:webbrowser.open(f"http://127.0.0.1:{port}")).start()
    print(f"AutoTest: http://127.0.0.1:{port}  |  Ctrl+C 关闭平台")
    uvicorn.run(app,host="127.0.0.1",port=port,log_level="warning")
