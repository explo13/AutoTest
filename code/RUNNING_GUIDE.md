# AutoTest：Windows 运行、测试及提交指南

## 1. 放置文件（适合已创建 D:\AutoTest\.venv 的同学）

下载项目 ZIP，先解压到临时文件夹。打开解压出来的 AutoTest 文件夹，把里面的以下内容复制到已有的 `D:\AutoTest`：

- `code` 文件夹
- `video` 文件夹
- `README.md`
- `LICENSE`
- `.gitignore`

不要删除已有的 `.venv`，也不要再额外套一层 AutoTest 文件夹。最终结构如下：

```
D:\AutoTest
├─ .venv
├─ code
│  ├─ app.py
│  ├─ autotest
│  ├─ static
│  ├─ sample_targets
│  ├─ tests
│  ├─ requirements.txt
│  ├─ requirements-demo.txt
│  ├─ install.bat
│  ├─ build_demo.bat
│  └─ start.bat
├─ video
├─ README.md
├─ LICENSE
└─ .gitignore
```

注意：Windows 可能隐藏已知文件扩展名。打开资源管理器的“查看 > 显示 > 文件扩展名”即可区分 .bat/.py。

## 2. 安装依赖

打开 CMD（Win+R，输入 cmd），依次运行：

```bat
cd /d D:\AutoTest
call .venv\Scripts\activate.bat
python --version
python -m pip install -r code\requirements-demo.txt
```

预期 Python 3.11.5，第三条依赖命令在已有 Python 3.11 虚拟环境中安装 FastAPI、Uvicorn、psutil、Pillow、pywinauto、pywin32、Pydantic、PyInstaller 等。安装需要能够连接可信的 Python 包仓库。如果报错，先记录完整提示，不要随意重装系统 Python 或关闭杀毒软件。

也可双击 `D:\AutoTest\code\install.bat`；脚本会检查虚拟环境并安装相同依赖。

## 3. 可选：运行平台自身单元测试

在虚拟环境内执行：

```bat
cd /d D:\AutoTest\code
python -m unittest discover -s tests -v
cd /d D:\AutoTest
```

这是测试程序的生命周期、去重、配置、报告逻辑等的软件单元测试。测试替身只在 tests 中存在，不是生产平台的假结果。

## 4. 构建课程演示 EXE

示例软件是使用 Win32 原生控件独立编写的 GUI。Windows 上构建：

```bat
cd /d D:\AutoTest
call code\build_demo.bat
```

等待 PyInstaller 两次构建结束。两套 EXE 各自需要整个 dist 子目录中的依赖文件，不要单独把 EXE 移出该目录。

构建输出：

```
D:\AutoTest\code\sample_targets\dist\DeskDemoBug\DeskDemoBug.exe
D:\AutoTest\code\sample_targets\dist\DeskDemoFixed\DeskDemoFixed.exe
```

含缺陷版在空列表上进行"生成统计预览"时会实际产生 ZeroDivisionError，修复版会检测空列表并显示正常提示。已知缺陷是专为验证测试平台编写的，不能宣称是在第三方真实应用中发现的新 Bug。

如果 Windows Defender 误报或拦截自行构建的程序，不要关闭安全功能：先检查提示和代码来源，把具体错误发来进一步排查。

## 5. 启动网页

在 CMD 中执行:

```bat
cd /d D:\AutoTest
call .venv\Scripts\activate.bat
python code\app.py
```

或双击 `code/start.bat`。通常浏览器自动打开：

http://127.0.0.1:5000

不要关闭 CMD 窗口；它运行本地后台服务。浏览器关闭不会结束服务。测试结束后，可在 CMD 按 Ctrl+C 停止整个服务。先停止正在运行的测试再关闭服务。

若 5000 端口已被使用，CMD 下：

```bat
set AUTOTEST_PORT=5001
python code\app.py
```

通过 http://127.0.0.1:5001 访问。

### PyCharm（可选）

File > Open 选择 `D:\AutoTest`，Python Interpreter 选择已有解释器 `D:\AutoTest\.venv\Scripts\python.exe`。不要求使用 VS Code。可打开 code/app.py，运行当前文件；如 IDE 配置不便，直接从 CMD 启动更简单。

## 6. 第一轮真实测试：已知缺陷的软件

1. 在网页进入“新建测试”。
2. 软件目录填写 `D:\AutoTest\code\sample_targets\dist\DeskDemoBug`。
3. 点击“扫描 EXE”并选中 DeskDemoBug.exe。不要预先打开该软件。
4. 选择“控件探索”，轮数 2 或 3，每轮最大操作数 12，操作间隔 1 秒，随机种子可填写 42。
5. 保留“保存操作截图”；不启用坐标和文本输入；确认可信软件，开始测试。
6. 保持桌面解锁，窗口可见。测试平台会自动启动 EXE 并操作允许的按钮。网页自动刷新测试进度、运行情况、截图与操作记录。
7. 程序触发空数据统计异常后可能立即退出；本轮提前结束，下一轮重新启动。查看“异常报告”中的错误详情、异常前截图、实际触发事件与堆栈。
8. 若没有触发缺陷，不要手工制造平台结果。检查“事件记录”是否有点击“生成统计预览”；可尝试增加操作数、调整窗口、关闭现有实例或提供日志协助调试。
9. 结束后可下载报告 ZIP；解压后打开 report.html。ZIP 包含 report.json、真实截图及过程日志。

## 7. 对照测试：修复版

待前一任务结束后，选择修复版目录：

```text
D:\AutoTest\code\sample_targets\dist\DeskDemoFixed
```

选择 DeskDemoFixed.exe，沿用同样测试模式、种子、轮数和动作上限。修复版对空列表进行了校验，预期可完成操作而不崩溃。查看 0 个确认 Bug、实际操作统计、事件详情和 CPU/RSS 趋势。结果必须以实际运行数据为准。

## 8. 测试第三方软件

可以选择本机可信、具备独立 EXE 启动入口、无账号及无敏感数据的轻量桌面应用测试（关闭已有实例）。先采用控件探索；部分应用可能没有可访问控件，因此事件会记录跳过而不报告 Bug。

商业应用（微信、音乐软件等）往往有多进程、单实例或自绘窗口限制。不要在登录的个人账号中随机点击或输入；不要测试支付、删除、通信或系统设置等高风险程序。仅在隔离环境中考虑显式开启坐标探索，且目标窗口必须在前台。无账号和数据的示例软件最适合演示。测试期间不要操作软件窗口；使用 Ctrl+Shift+F12 可以请求紧急停止（当前自动化调用返回后生效）。如果目标失去可见窗口或持续无响应，则平台保留现场并停止；不强行杀死进程。

## 9. 建议录屏（2–4 分钟）

- 展示本地平台页面和软件目录配置。
- 执行修复版或普通软件测试，在监控页展示操作统计、实时目标窗口截图、CPU/内存趋势。
- 查看正常测试的事件详情。
- 执行已知缺陷版，展示真实触发的异常截图、异常堆栈、去重结果、报告导出。
- 打开历史记录，证明每个任务独立保存。

使用 Windows 自带录屏工具或电脑已有录屏软件，最好在录屏时将浏览器和待测窗口合理安排，保证都可见。录制前隐藏个人信息，不录入真实账号。

将真实录制视频命名为 `demo.mp4`，放在 `D:\AutoTest\video\demo.mp4`。当前 `video/README.md` 是待录制说明，ZIP 不包含伪造视频。录屏完成后检查文件可以播放，尽可能控制视频大小。

## 10. 上传 GitHub（测试验证、录屏完成后）

建议建立一个空的公开 GitHub 仓库 AutoTest；不要在创建处生成额外 README，以免产生初始提交冲突。

在 CMD 中执行：

```bat
cd /d D:\AutoTest
git init
git add .
git status
git commit -m "Implement Windows desktop automated testing platform"
git branch -M main
git remote add origin https://github.com/你的用户名/AutoTest.git
git push -u origin main
```

将远程地址替换为自己的真实仓库地址。GitHub 认证按 Git Credential Manager 或网页登录流程完成，不要把密码或令牌写入项目。首次提交可能需要配置 git user.name / user.email，可按 Git 的提示处理。

检查 git status 确保没有加入 .venv、code/data、构建生成的 dist/build、pycache、IDE 配置等。报告原始日志与截图可能包含隐私；不应默认公开。提交的是可编译的示例源码及构建脚本，不是必须上传占用空间很大的 EXE 构建目录。最终仓库要有 code/ 和 video/，测试代码、说明与视频真实完整。

## 11. 文件说明

| 文件/目录 | 作用 |
|---|---|
| code/app.py | FastAPI 入口及本地 HTTP 接口 |
| code/autotest/config.py | 目录扫描、参数校验 |
| code/autotest/windows_backend.py | Windows 进程族、UIA、Win32 操作、响应检查、截图、事件日志 |
| code/autotest/runner.py | 测试任务执行、监测、去重、轮次与停止控制 |
| code/autotest/store.py | SQLite 数据存储 |
| code/autotest/report.py | JSON/HTML/ZIP 报告 |
| code/static/index.html | 网页结构 |
| code/static/style.css | 视觉样式及响应式布局 |
| code/static/app.js | 前端交互、统计图表及接口调用 |
| code/sample_targets/demo_app.py | 原生 GUI 含缺陷/修复版源码 |
| code/tests/test_core.py | 平台逻辑单元测试 |
| code/data/ | 运行时自动生成的私有历史和证据 |
| code/requirements*.txt | Python 依赖 |
| code/*.bat | 安装、构建、启动辅助脚本 |
| video/ | 真实课程演示视频 |
