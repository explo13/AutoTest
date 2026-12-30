# AutoTest — Windows 桌面软件自动化测试平台

AutoTest 是一个用于软件测试课程的本地动态测试工具。输入待测软件所在目录，扫描并选择 Windows EXE 程序，通过允许的 Windows UI Automation / Win32 控件和可选的窗口内坐标操作执行测试，监测实际运行结果，保存测试事件、窗口截图及异常证据，并生成报告。

## 项目功能

- 目录扫描、EXE 选择、测试轮数与操作上限、随机种子、操作间隔、动作比例配置。
- 控件探索、综合测试、显式授权的随机坐标探索；可选搜索/筛选输入。
- 实时进度、CPU（目标进程族占用按全机逻辑核心归一化）、RSS 内存监测、窗口响应、动作统计。
- 事件历史、执行方法、实际目标控件、动作、位置、状态、前后截图。
- 确认崩溃、疑似异常与自动化调用失败分开记录；退出码、运行异常日志、可取得的 Windows Application Error（事件 ID 1000）证据。
- Bug 按错误类型、退出码及日志末项去重，保留重复触发和来源事件。
- SQLite 本地保存历史；下载 JSON 或含 HTML、JSON、真实证据及日志的 ZIP 报告。
- 一对包含已知缺陷 / 修复后的原生 Windows GUI 示例，可本地编译为 EXE。

平台本身是 Python Web 服务，实际测试对象是 Windows 桌面 EXE，而不是 Python 命令行程序。

## 运行环境

Windows 10/11、Python 3.11（推荐 64 位）、交互式且已解锁的 Windows 桌面。使用 Edge 或 Chrome 打开网页。不需要 Android SDK、Node.js、Docker 或云端服务。

## 快速开始

下载或解压项目文件到独立目录，所有代码位于 `code/`。详细步骤见 [运行及提交指南](code/RUNNING_GUIDE.md)。

在 CMD 中执行（如已有 Python 3.11 虚拟环境，可跳过第一条）：

```bat
py -3.11 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r code\requirements-demo.txt
call code\build_demo.bat
python code\app.py
```

打开 http://127.0.0.1:5000 。默认只在本机监听。

也可以双击 `code/install.bat`、`code/build_demo.bat`、`code/start.bat`，按顺序执行。

## 示例测试

- 含缺陷版目录：`code/sample_targets/dist/DeskDemoBug/`
- 修复版目录：`code/sample_targets/dist/DeskDemoFixed/`

选择 **控件探索** 或综合模式，例如设置 2 轮、每轮 24 次操作、1 秒间隔，随机种子设为 42，保留截图，选择可信软件确认。默认不启用坐标探索。两版均由同一源码构建；含缺陷版在空数据集上计算均值时会真实触发除零异常、写入异常堆栈并异常退出，修复版对空数据集提前校验。测试引擎没有写死触发序列或 Bug 结果，实际选择按钮并通过运行证据判定。

每次任务完成后如软件仍然开着，请先正常关闭示例软件，再开始下一次测试。平台不会自动删除程序数据或强制结束用户软件。

## 实际测试结果

项目已在 Windows 本机完成真实桌面软件运行测试。以下数据来自实际测试界面记录，非模拟结果；含缺陷版与修复版采用相同的随机种子 42、2 轮、每轮最多 24 次操作。

| 测试对象 | 实际处理 / 计划上限 | 调用成功 | 确认崩溃 | 独立确认 Bug | 已尝试控件 |
| --- | ---: | ---: | ---: | ---: | ---: |
| DeskDemoBug.exe（含缺陷版） | 9/48 | 9 | 2 | 1 | 4 |
| DeskDemoFixed.exe（修复版） | 48/48 | 48 | 0 | 0 | 4 |
| 7zFM.exe（7-Zip 文件管理器） | 40/40 | 40 | 0 | 0 | 10 |

含缺陷版测试捕获到点击“生成统计预览”后触发的 `ZeroDivisionError: division by zero`，退出码为 1。平台保存异常前截图、触发操作和异常堆栈，并将两次重复崩溃合并为 1 个独立 Bug。修复版完成全部计划操作，未检测到崩溃；7-Zip 测试（2 轮、每轮最多 20 次操作）也未检测到崩溃。

未检测到异常仅表示在该次测试的实际探索范围内未发现问题，不代表软件不存在其他缺陷。确认崩溃与调用成功的含义不同（自动化调用完成后，软件仍可能崩溃）。

## 测试过程视频

[查看测试过程视频](video/test_video.mp4)。视频用于展示真实测试任务的配置、自动运行过程和异常报告。

## AI 辅助开发与对话记录

本项目使用 ChatGPT 辅助开展需求讨论、技术方案设计、代码生成、界面设计、运行调试及问题修复。实际 Windows 测试由使用者在本地执行。

[查看项目开发相关对话记录（精简版）](prompt/chat_history.md)（需求讨论、实现过程、测试反馈与迭代修复等）。

## 测试和边界

- 真实桌面测试仅可在 Windows 交互式会话运行。已在 Windows 本机验证上述示例和 7-Zip 的动态测试流程；此外，任务引擎的部分逻辑通过了 12 项本地单元测试（含隔离测试替身，不代表对所有 Windows 软件的兼容性验证）。
- 测试默认是保守的控件探索，未知/高风险控件可能被跳过；不保证所有 EXE 可被启动、找到窗口或自动操作，也不保证发现所有业务缺陷。
- 目标 EXE 不应已有运行实例。多进程应用、商店应用、启动器、管理员权限软件、GPU 自绘界面可能受到限制。平台不提权，也不尝试绕过安全限制。
- 进程零退出不等于崩溃；一般非零退出码属于疑似异常；已知致命退出码、未处理异常堆栈或严格匹配的 Windows Application Error 日志用于确认崩溃。窗口持续无响应是待核实异常，不等于崩溃。
- CPU/内存为采样统计，不以高占用自动判定 Bug。操作成功指自动化调用完成，不保证业务正确。测试轮等于事件批次，正常时沿用软件会话；崩溃后若程序已退出，在下一轮重新启动。不清除用户数据。
- 随机种子只控制候选动作选择，由于软件状态和系统调度变化，不能宣称完全确定性重放。
- 崩溃以后窗口可能已退出，因此崩溃后截图可能不可得；用实际崩溃前截图与日志定位。GPU/自绘窗口截图可能为空白或不完整。平台不生成假截图。
- 仅测试可信、有权测试且不含重要数据的程序。搜索文本或点击都可能改变应用状态；真正商业软件请只在隔离的无账号测试环境测试。坐标探索默认关闭，尤其不适合登录了账号、支付、通信或文件管理软件。截图与日志可能包含隐私，发布前检查。

## 目录结构

```text
AutoTest/
├── code/
│   ├── app.py
│   ├── autotest/             # Windows 适配、任务引擎、数据存储和报告
│   ├── static/               # 本地网页 HTML、CSS、JavaScript
│   ├── sample_targets/       # 原生 GUI 样例源码，EXE 由本地构建
│   ├── tests/                # 自动化单元测试
│   ├── requirements.txt
│   ├── requirements-demo.txt
│   ├── install.bat
│   ├── build_demo.bat
│   ├── start.bat
│   └── RUNNING_GUIDE.md
├── video/
│   └── test_video.mp4              # 实际测试过程录屏
├── prompt/
│   └── chat_history.md       # 项目开发过程对话记录（精简版）
├── README.md
├── LICENSE
└── .gitignore
```

运行后自动生成 `code/data/`（数据库、截图、日志）；默认忽略该目录、虚拟环境和构建产物，不将私人测试数据上传 GitHub。测试代码可通过 `cd code` 后运行 `python -m unittest discover -s tests -v`。

参考思想：课程示例 [Android 教学测试平台](https://github.com/jinglingsun/android-testing-platform)（动态运行、事件证据、崩溃报告）。AutoTest 是独立实现的 Windows 桌面测试项目，不复刻其 Android 源码。

MIT License
