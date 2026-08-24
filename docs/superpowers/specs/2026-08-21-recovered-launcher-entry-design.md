# 恢复版一键启动入口设计

## 目标

修复根目录一键启动入口仍调用旧版 `launcher.py` 的问题，使 `start_console.cmd` / `start_console.vbs` 启动当前恢复版运行目录，同时继续复用根目录已有的 Python 虚拟环境。

## 方案比较

### 方案 A：根入口重定向到恢复版启动器

保留根目录 `.venv` 和现有双击入口，只让 `start_console.vbs` 将 `launcherPath` 与工作目录切换到 `work/recovery-autostash-38e10b6`。

改动最小、可以立即消除旧 Flask 与新 Worker 的冲突。本次采用。

### 方案 B：将恢复版代码整体覆盖回根工作区

长期结构更清晰，但当前根仓库仍在旧 checkpoint，且 `.git` 写入受 ACL 限制。此操作涉及大量文件和 Git 状态，不属于本次最小启动修复。

暂不采用。

### 方案 C：增加第二个“恢复版启动”快捷入口

不修改旧入口，但用户仍可能误点旧入口并再次停止新 Flask，无法消除冲突来源。

不采用。

## 启动路径

- 入口脚本：根目录 `start_console.vbs`
- Python：根目录 `.venv/Scripts/pythonw.exe`
- 运行目录：根目录 `work/recovery-autostash-38e10b6`
- 启动器：运行目录中的 `launcher.py`
- 控制台：`http://127.0.0.1:5000/console/overview`

`shell.CurrentDirectory` 必须设置为恢复版运行目录，保证相对数据库、日志和配置路径继续指向已经恢复的数据，而不是根目录旧数据。

## 错误处理

入口依次检查根目录 Python、恢复版运行目录和恢复版 `launcher.py`。任一缺失时显示明确错误并退出，不回退到旧 `launcher.py`，防止再次启动错误版本。

## 验证

- 静态测试确认脚本包含恢复版相对路径，并将当前目录设置为恢复版运行目录。
- Windows Script Host 语法检查继续通过。
- 实际启动后，5000 端口只有一个监听实例。
- `/console/overview`、`/console/page-elements`、`/console/receipts` 返回 200。
- 元素接口仍返回 8 条，执行历史仍返回 14 条。
- Campaign 租约包含恢复版项目指纹，队列无正在执行任务。

## 回滚

如入口变更本身异常，只恢复 `start_console.vbs` 的切换前副本。不得通过回退到旧启动器来维持运行；可继续使用已经验证的恢复版启动命令启动服务。
