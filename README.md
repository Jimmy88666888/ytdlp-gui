# yt-dlp GUI · 视频下载器

给 [yt-dlp](https://github.com/yt-dlp/yt-dlp) 套一个 Windows 图形界面，tkinter 单文件实现，除 yt-dlp 本身外没有第三方 GUI 依赖。粘贴链接、选画质、点开始即可，支持批量、字幕、封面、Cookie 登录站点。

## 功能

- **批量下载**：一行一个链接，逐条执行并汇总「成功 N / 失败 M」。
- **6 种画质预设**：最高画质（音视频自动合并）、MP4 ≤1080P、≤720P、≤480P、仅音频转 MP3（192k）、仅音频原始音质。
- **字幕**：下载中文/英文字幕并自动转 `srt`，站点没有则跳过。
- **封面**：保存封面图，MP3 场景可嵌入音频标签。
- **播放列表**：默认只下第一个视频，勾选后下载整个列表。
- **登录站点**：从 Chrome / Edge / Firefox 读取 Cookie，用于会员或需登录的内容。
- **高级参数**：透传任意 yt-dlp 命令行参数（如 `--proxy`、`--extractor-args`），界面上的设置优先级更高。
- **实时反馈**：进度条、速度、剩余时间、彩色日志。
- **仅查询信息**：不下载，只解析标题、时长、来源。
- **记忆配置**：目录、画质、命名、选项与链接在退出时自动保存。

## 环境要求

| 依赖 | 说明 |
|---|---|
| Windows 10 / 11 | 使用 `os.startfile` 打开目录，仅支持 Windows |
| Python 3.8+ | 官方安装包自带 tkinter |
| yt-dlp | `python -m pip install -U yt-dlp` |
| ffmpeg | 合并音视频、转 MP3、转字幕需要；**不装则这些功能会失败** |

安装 ffmpeg（任选一种）：

```powershell
winget install Gyan.FFmpeg
# 或
scoop install ffmpeg
```

## 快速开始

1. 安装上面的依赖，确认命令行里 `yt-dlp` 可用、`ffmpeg -version` 有输出。
2. 双击 `启动.bat`（无控制台窗口）；排查问题用 `调试启动.bat`（带控制台，能看到报错）。
3. 粘贴链接 → 选择画质与保存位置 → 点「开始下载」。

> `启动.bat` 会依次尝试 `pythonw`、`pyw`、`py -w`，不依赖某台机器上的固定 Python 路径。

## 使用要点

### 画质预设

| 预设 | 实际格式串 |
|---|---|
| 最高画质（视频+音频自动合并） | `bv*+ba/b` |
| MP4 · 1080P 以内 | `bv*[height<=1080]+ba/b[height<=1080]` |
| MP4 · 720P 以内 | `bv*[height<=720]+ba/b[height<=720]` |
| MP4 · 480P 以内（省空间） | `bv*[height<=480]+ba/b[height<=480]` |
| 仅音频 · 转 MP3 | `ba/b` + FFmpegExtractAudio 192k |
| 仅音频 · 原始音质 | `ba/b` |

选 MP4 预设时会加 `merge_output_format=mp4`；选 MP3 时会加音频提取后处理。

### 文件命名

默认 `%(title).120s [%(id)s].%(ext)s`，即「标题 [视频ID].扩展名」。也可以点「原始文件名」换成含上传者等字段的模板，支持 yt-dlp 的全部输出模板变量。

### Cookie

需要登录的站点（会员视频、私密内容）在「登录站点」里选对应浏览器，程序会通过 `cookiesfrombrowser` 读取。读取时该浏览器最好已关闭，否则部分版本会因数据库锁定失败。

### 高级参数

输入框里按 yt-dlp 命令行写法填，例如：

```
--proxy http://127.0.0.1:7890
--extractor-args youtube:player_client=web
```

参数会先解析再与界面设置合并，**界面上的关键项（格式、输出目录、命名、Cookie）优先**，避免被高级参数覆盖。

## 配置

首次运行会在同目录生成 `ytdlp_gui_config.json`，保存上次的目录、画质、命名、字幕/封面/播放列表开关、浏览器、高级参数和链接。想恢复默认就删掉它。

`config.example.json` 是配置模板，字段含义相同。

## 自检

无界面自检（会创建隐藏窗口，验证界面构建与参数拼装）：

```bash
python ytdlp_gui.py --selftest
# 输出 SELFTEST PASS
```

## 常见问题

**提示缺少 yt-dlp**

```bash
python -m pip install -U yt-dlp
```

**日志里出现 ffmpeg 相关错误**

合并或转 MP3 必须有 ffmpeg，且要在 `PATH` 里。装好后重开程序（环境变量不会热更新）。

**Cookie 读取失败**

先关闭对应浏览器再试；Chrome 新版本的加密方式变化较快，必要时升级 yt-dlp 到最新版。

**下载很慢或 403**

多数是站点限速或需要特定客户端参数，可用高级参数指定代理，或先升级 yt-dlp 再重试。

**界面能开但一按开始就崩**

用 `调试启动.bat` 运行，把控制台里的 traceback 复制出来，通常是 yt-dlp 版本过旧。

## 项目结构

```
ytdlp-gui/
├── ytdlp_gui.py            # 主程序，单文件
├── config.example.json     # 配置模板
├── 启动.bat                # 无控制台启动，自动探测 Python
├── 调试启动.bat            # 带控制台启动，便于看报错
├── README.md
└── LICENSE
```

## 免责声明

本工具只是 yt-dlp 的图形外壳，不提供任何解析能力，也不内置任何站点规则。请仅用于下载你有权获取的内容，遵守目标站点的服务条款与当地版权法规，不要用于侵权传播或商业分发。

## 许可

MIT，见 [LICENSE](LICENSE)。