from pathlib import Path
import os, re, secrets
from pydantic import BaseModel, Field, model_validator
from typing import Literal

SKIP = re.compile(r"unins|uninstall|setup|installer|updat|crashpad|crashreport|helper|service|repair|redist|reporter|elevat",re.I)

def scan_directory(directory):
    root=Path(directory).expanduser().resolve()
    if not root.is_dir():
        raise ValueError("目录不存在或无法访问，请输入软件所在的真实本地目录。")
    found=[]
    # bounded, two levels below root; skip symlinks/reparse subdirectories
    for current, dirs, files in os.walk(root,followlinks=False):
        rel=Path(current).relative_to(root)
        if len(rel.parts)>=2: dirs[:]=[]
        dirs[:]=[d for d in dirs if not d.startswith(".") and d.lower() not in ("cache","temp","logs","node_modules") and not (Path(current)/d).is_symlink()]
        for filename in files:
            if not filename.lower().endswith(".exe"): continue
            p=Path(current)/filename
            try:
                if not p.is_file() or not p.resolve().is_relative_to(root): continue
                found.append({"name":filename,"path":str(p.resolve()),"relative":str(p.relative_to(root)),"helper":bool(SKIP.search(filename)),"depth":len(rel.parts)})
            except OSError: continue
            if len(found)>=300: break
        if len(found)>=300: break
    found.sort(key=lambda x:(x["helper"],x["depth"],x["name"].lower()))
    return found

class TestConfig(BaseModel):
    directory: str
    executable: str
    rounds: int=Field(default=3,ge=1,le=20)
    max_actions: int=Field(default=30,ge=1,le=300)
    strategy: Literal["smart","random","mixed"]="mixed"
    interval: float=Field(default=1.0,ge=0.5,le=10)
    hang_timeout: int=Field(default=5,ge=3,le=30)
    seed: int|None=Field(default=None,ge=0,le=2**32-1)
    click_weight: int=Field(default=65,ge=0,le=100)
    input_weight: int=Field(default=20,ge=0,le=100)
    scroll_weight: int=Field(default=15,ge=0,le=100)
    screenshots: bool=True
    allow_coordinates: bool=False
    allow_text: bool=False
    trusted: bool=False

    @model_validator(mode="after")
    def check_config(self):
        root=Path(self.directory).expanduser().resolve()
        exe=Path(self.executable).expanduser().resolve()
        if not root.is_dir() or not exe.is_file() or exe.suffix.lower()!=".exe" or not exe.is_relative_to(root):
            raise ValueError("请选择位于待测目录内的有效 EXE 文件。")
        if SKIP.search(exe.name):
            raise ValueError("请选择主程序，而不是安装、卸载、更新、辅助或服务程序。")
        if not self.trusted: raise ValueError("请确认目标是可信软件，并允许平台对它进行本地测试。")
        if self.click_weight+self.input_weight+self.scroll_weight!=100:
            raise ValueError("三类操作的比例之和必须为 100。")
        if self.strategy=="random" and not self.allow_coordinates:
            raise ValueError("纯随机坐标探索需勾选坐标测试许可。")
        if self.seed is None: self.seed=secrets.randbelow(2**32)
        self.directory=str(root); self.executable=str(exe)
        return self
