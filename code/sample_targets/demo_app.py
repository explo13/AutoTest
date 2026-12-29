"""Native Win32 GUI for a seeded-defect / fixed comparison.
Build the same source as DeskDemoBug.exe and DeskDemoFixed.exe.
The seeded defect is a real ZeroDivisionError when previewing an empty dataset.
"""
import os
import sys
import tempfile
import traceback
from pathlib import Path
import win32api
import win32con
import win32gui

FIXED = "fixed" in Path(sys.executable).stem.lower() or "--fixed" in sys.argv
VERSION = "修复版" if FIXED else "含缺陷版"
state = {"items": [], "status": None, "result": None, "title": None}
controls = []
instance = None
font = None
# Win32 DEFAULT_GUI_FONT stock object index; some pywin32 versions do not expose the constant.
DEFAULT_GUI_FONT_INDEX = 17

def label(hwnd, text, x, y, w, h):
    handle=win32gui.CreateWindowEx(0,"Static",text,win32con.WS_CHILD|win32con.WS_VISIBLE,x,y,w,h,hwnd,0,instance,None)
    if font:
        win32gui.SendMessage(handle,win32con.WM_SETFONT,font,True)
    controls.append(handle); return handle

def button(hwnd, text, idx, x, y, w=160, h=40):
    handle=win32gui.CreateWindowEx(0,"Button",text,win32con.WS_CHILD|win32con.WS_VISIBLE|win32con.WS_TABSTOP|getattr(win32con,"BS_PUSHBUTTON",0),x,y,w,h,hwnd,idx,instance,None)
    if font:
        win32gui.SendMessage(handle,win32con.WM_SETFONT,font,True)
    controls.append(handle); return handle

def update(title, detail):
    win32gui.SetWindowText(state["status"],title)
    win32gui.SetWindowText(state["result"],detail)

def preview():
    # The empty dataset is an ordinary reachable state; the bug is the missing denominator validation.
    values=state["items"]
    if FIXED and not values:
        update("预览完成","当前还没有数据，均值不可用。"); return
    avg=sum(values)/len(values)
    update("预览完成",f"记录数：{len(values)}    总计：{sum(values):.0f}    均值：{avg:.2f}")

def action(idx):
    if idx==101: update("概览","当前数据集为空。选择统计预览可计算平均数。")
    elif idx==102: update("查看详情",f"已加载 {len(state['items'])} 条记录；本示例用于测试空数据边界。")
    elif idx==103: preview()
    elif idx==104: update("关于 / 帮助","桌面数据查看器 · 课程测试样例 · "+VERSION)

def crash_with_traceback():
    text=traceback.format_exc()
    path=Path(os.environ.get("AUTOTEST_CRASH_LOG",str(Path(tempfile.gettempdir())/"DeskDemoCrash.log")))
    try: path.write_text(text,encoding="utf-8")
    except OSError: pass
    # Process-top-level fatal outcome: not a mock result. No crash is reported from the tester itself.
    os._exit(1)

def wndproc(hwnd,msg,wparam,lparam):
    if msg==win32con.WM_COMMAND:
        try: 
            action(int(wparam) & 0xFFFF)
        except Exception:
            crash_with_traceback()
        return 0
    if msg==win32con.WM_DESTROY:
        win32gui.PostQuitMessage(0); return 0
    return win32gui.DefWindowProc(hwnd,msg,wparam,lparam)

def main():
    global instance, font
    instance=win32api.GetModuleHandle(None)
    try:
        font=win32gui.GetStockObject(DEFAULT_GUI_FONT_INDEX)
    except Exception:
        font=None  # Native default font is acceptable if the optional stock object fails.
    klass=win32gui.WNDCLASS()
    klass.hInstance=instance; klass.lpszClassName="AutoTestNativeDataBrowser_"+("Fixed" if FIXED else "Bug")
    klass.lpfnWndProc=wndproc; klass.hCursor=win32gui.LoadCursor(0,getattr(win32con,"IDC_ARROW",32512))
    klass.hbrBackground=getattr(win32con,"COLOR_WINDOW",5)+1
    atom=win32gui.RegisterClass(klass)
    hwnd=win32gui.CreateWindow(klass.lpszClassName,"DeskDemo · 桌面数据查看器（"+VERSION+"）",
        win32con.WS_OVERLAPPEDWINDOW|win32con.WS_VISIBLE,120,100,650,430,0,0,instance,None)
    label(hwnd,"DeskDemo   |   桌面数据查看器",24,20,580,32)
    label(hwnd,"数据集：空列表（0 条记录）        数据源：本地测试样例",24,63,590,25)
    button(hwnd,"查看概览",101,24,110,175)
    button(hwnd,"查看详情",102,219,110,175)
    button(hwnd,"生成统计预览",103,414,110,175)
    button(hwnd,"关于 / 帮助",104,24,166,175)
    label(hwnd,"当前操作结果",24,230,580,20)
    state["status"]=label(hwnd,"等待操作",24,260,580,24)
    state["result"]=label(hwnd,"请尝试操作上方的功能按钮。",24,294,580,70)
    win32gui.ShowWindow(hwnd,win32con.SW_SHOW); win32gui.UpdateWindow(hwnd)
    win32gui.PumpMessages()

if __name__=="__main__":
    try:
        main()
    except Exception:
        # Also preserve real startup exceptions instead of leaving a bootloader dialog alive.
        crash_with_traceback()
