# -*- coding: utf-8 -*-
"""
视频下载器 —— yt-dlp 图形界面
用法：双击「双击启动.bat」，或命令行运行 pythonw "ytdlp_gui.py"
"""

import json
import os
import queue
import sys
import threading
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

try:
    import yt_dlp
except Exception:  # 未安装 yt-dlp 时给出友好提示
    _root = tk.Tk()
    _root.withdraw()
    messagebox.showerror(
        "缺少 yt-dlp",
        "没有检测到 yt-dlp 库。\n\n请在命令行执行：\n    python -m pip install -U yt-dlp",
    )
    sys.exit(1)

APP_TITLE = "视频下载器 (yt-dlp)"
CONFIG_PATH = Path(__file__).with_name("ytdlp_gui_config.json")
DEFAULT_DIR = str(Path.home() / "Downloads")

# 画质预设：显示名 -> (格式串, 是否转 mp3)
PRESETS = [
    ("最高画质（视频+音频自动合并）", "bv*+ba/b", False),
    ("MP4 · 1080P 以内", "bv*[height<=1080]+ba/b[height<=1080]", False),
    ("MP4 · 720P 以内", "bv*[height<=720]+ba/b[height<=720]", False),
    ("MP4 · 480P 以内（省空间）", "bv*[height<=480]+ba/b[height<=480]", False),
    ("仅音频 · 转 MP3", "ba/b", True),
    ("仅音频 · 原始音质", "ba/b", False),
]
PRESET_MAP = {name: (fmt, to_mp3) for name, fmt, to_mp3 in PRESETS}

BROWSER_CHOICES = [("不使用浏览器 Cookie", None), ("Chrome", "chrome"), ("Edge", "edge"), ("Firefox", "firefox")]


class Canceller(Exception):
    """内部信号：用户点了取消。"""


class DownloaderApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.q = queue.Queue()
        self.worker = None
        self.cancel_event = threading.Event()

        root.title(APP_TITLE)
        root.geometry("780x620")
        root.minsize(680, 520)
        try:
            ttk.Style().theme_use("clam")
        except Exception:
            pass

        self._build_vars()
        self._build_widgets()
        self._load_config()
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.after(120, self._drain_queue)

    # ---------- 界面 ----------
    def _build_vars(self):
        self.var_urls = tk.StringVar()
        self.var_dir = tk.StringVar(value=DEFAULT_DIR)
        self.var_preset = tk.StringVar(value=PRESETS[0][0])
        self.var_filename = tk.StringVar(value="%(title).120s [%(id)s].%(ext)s")
        self.var_sub = tk.BooleanVar(value=False)
        self.var_playlist = tk.BooleanVar(value=False)
        self.var_thumb = tk.BooleanVar(value=False)
        self.var_browser = tk.StringVar(value=BROWSER_CHOICES[0][0])
        self.var_extra = tk.StringVar()
        self.var_status = tk.StringVar(value="就绪")
        self.var_progress_text = tk.StringVar(value="")

    def _build_widgets(self):
        pad = {"padx": 10, "pady": 6}
        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True)

        # 链接输入
        f1 = ttk.LabelFrame(body, text="视频链接（每行一个，可批量）")
        f1.pack(fill="x", **pad)
        self.txt_urls = tk.Text(f1, height=4, wrap="word", font=("Microsoft YaHei UI", 10))
        self.txt_urls.pack(fill="x", padx=8, pady=8)

        # 保存位置
        f2 = ttk.LabelFrame(body, text="保存位置")
        f2.pack(fill="x", **pad)
        row2 = ttk.Frame(f2)
        row2.pack(fill="x", padx=8, pady=8)
        ttk.Entry(row2, textvariable=self.var_dir).pack(side="left", fill="x", expand=True)
        ttk.Button(row2, text="浏览…", width=8, command=self._choose_dir).pack(side="left", padx=(6, 0))

        # 选项
        f3 = ttk.LabelFrame(body, text="下载选项")
        f3.pack(fill="x", **pad)
        grid = ttk.Frame(f3)
        grid.pack(fill="x", padx=8, pady=8)
        grid.columnconfigure(1, weight=1)

        ttk.Label(grid, text="画质/类型").grid(row=0, column=0, sticky="w")
        cb = ttk.Combobox(grid, textvariable=self.var_preset, state="readonly",
                          values=[p[0] for p in PRESETS])
        cb.grid(row=0, column=1, sticky="ew")
        cb.bind("<<ComboboxSelected>>", self._sync_ext)

        ttk.Label(grid, text="文件命名").grid(row=1, column=0, sticky="w")
        name_row = ttk.Frame(grid)
        name_row.grid(row=1, column=1, sticky="ew", pady=(4, 0))
        name_row.columnconfigure(0, weight=1)
        ttk.Entry(name_row, textvariable=self.var_filename).grid(row=0, column=0, sticky="ew")
        ttk.Button(name_row, text="原始文件名", width=11, command=lambda: self.var_filename.set("%(ext_attr)s%(title).120s [%(id)s].%(ext)s")).grid(row=0, column=1, padx=(6, 0))

        opts = ttk.Frame(grid)
        opts.grid(row=2, column=1, sticky="w", pady=(8, 0))
        ttk.Checkbutton(opts, text="下载字幕（中/英，无则跳过）", variable=self.var_sub).pack(side="left")
        ttk.Checkbutton(opts, text="保存封面图", variable=self.var_thumb).pack(side="left", padx=(12, 0))
        ttk.Checkbutton(opts, text="下载整个播放列表", variable=self.var_playlist).pack(side="left", padx=(12, 0))

        ttk.Label(grid, text="登录站点").grid(row=3, column=0, sticky="w", pady=(8, 0))
        brow = ttk.Frame(grid)
        brow.grid(row=3, column=1, sticky="w", pady=(8, 0))
        bc = ttk.Combobox(brow, textvariable=self.var_browser, state="readonly", width=20,
                          values=[b[0] for b in BROWSER_CHOICES])
        bc.pack(side="left")
        ttk.Label(brow, text="（下载需要会员/登录的视频时使用）").pack(side="left", padx=(8, 0))

        ttk.Label(grid, text="高级参数").grid(row=4, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(grid, textvariable=self.var_extra).grid(row=4, column=1, sticky="ew", pady=(8, 0))

        # 控制按钮
        f4 = ttk.Frame(body)
        f4.pack(fill="x", **pad)
        self.btn_start = ttk.Button(f4, text="开始下载", width=12, command=self._start)
        self.btn_start.pack(side="left")
        self.btn_probe = ttk.Button(f4, text="仅查询信息", width=12, command=lambda: self._start(probe=True))
        self.btn_probe.pack(side="left", padx=(6, 0))
        self.btn_cancel = ttk.Button(f4, text="取消", width=8, command=self._cancel, state="disabled")
        self.btn_cancel.pack(side="left", padx=(6, 0))
        self.btn_open = ttk.Button(f4, text="打开文件夹", width=12, command=self._open_dir)
        self.btn_open.pack(side="left", padx=(6, 0))
        ttk.Label(f4, textvariable=self.var_status).pack(side="right")

        # 进度
        f5 = ttk.Frame(body)
        f5.pack(fill="x", padx=16)
        self.bar = ttk.Progressbar(f5, maximum=100, length=400)
        self.bar.pack(fill="x")
        ttk.Label(f5, textvariable=self.var_progress_text, font=("Consolas", 9)).pack(anchor="w", pady=(2, 0))

        # 日志
        f6 = ttk.LabelFrame(body, text="日志")
        f6.pack(fill="both", expand=True, **pad)
        log_frame = ttk.Frame(f6)
        log_frame.pack(fill="both", expand=True, padx=8, pady=8)
        self.txt_log = tk.Text(log_frame, wrap="word", height=12, state="disabled",
                               background="#1e1e1e", foreground="#e6e6e6",
                               insertbackground="#e6e6e6", font=("Consolas", 9))
        sb = ttk.Scrollbar(log_frame, command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=sb.set)
        self.txt_log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.txt_log.tag_config("ok", foreground="#7ec699")
        self.txt_log.tag_config("err", foreground="#ef8a8a")
        self.txt_log.tag_config("info", foreground="#9ecbff")

    # ---------- 配置读写 ----------
    def _load_config(self):
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return
        for key, var in (("dir", self.var_dir), ("preset", self.var_preset),
                         ("filename", self.var_filename), ("sub", self.var_sub),
                         ("thumb", self.var_thumb), ("playlist", self.var_playlist),
                         ("browser", self.var_browser), ("extra", self.var_extra),
                         ("urls", self.var_urls)):
            if key in data:
                if key == "urls":
                    self.txt_urls.insert("1.0", data[key])
                else:
                    var.set(data[key])

    def _save_config(self):
        data = {
            "dir": self.var_dir.get(),
            "preset": self.var_preset.get(),
            "filename": self.var_filename.get(),
            "sub": self.var_sub.get(),
            "thumb": self.var_thumb.get(),
            "playlist": self.var_playlist.get(),
            "browser": self.var_browser.get(),
            "extra": self.var_extra.get(),
            "urls": self.txt_urls.get("1.0", "end").strip(),
        }
        try:
            CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _sync_ext(self, *_):
        """选“仅音频”时把容器扩展名跟着变一下，避免误解。"""
        _, to_mp3 = PRESET_MAP.get(self.var_preset.get(), PRESETS[0][1:])
        if to_mp3:
            self.var_progress_text.set("已选择转 MP3，需要本机已安装 ffmpeg")
        else:
            self.var_progress_text.set("")

    # ---------- 通用 ----------
    def _log(self, msg, tag=None):
        self.q.put(("log", msg, tag))

    def _choose_dir(self):
        d = filedialog.askdirectory(initialdir=self.var_dir.get() or DEFAULT_DIR, title="选择保存位置")
        if d:
            self.var_dir.set(os.path.normpath(d))

    def _open_dir(self):
        d = self.var_dir.get().strip() or DEFAULT_DIR
        try:
            os.makedirs(d, exist_ok=True)
            os.startfile(d)  # Windows
        except Exception as exc:
            messagebox.showwarning("无法打开文件夹", str(exc))

    def _cancel(self):
        self.cancel_event.set()
        self._log("已请求取消，正在停止当前下载…", "err")

    def _on_close(self):
        self._save_config()
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno("正在下载", "下载尚未完成，确定要退出吗？"):
                return
            self.cancel_event.set()
        self.root.destroy()

    # ---------- 构建 yt-dlp 参数 ----------
    def _build_opts(self, outdir, probe=False):
        fmt, to_mp3 = PRESET_MAP.get(self.var_preset.get(), (PRESETS[0][1], False))
        opts = {
            "format": fmt,
            "outtmpl": os.path.join(outdir, self.var_filename.get() or "%(title)s.%(ext)s"),
            "noplaylist": not self.var_playlist.get(),
            "quiet": True,
            "no_warnings": True,
            "ignoreerrors": False,
            "progress_hooks": [self._hook],
            "postprocessor_hooks": [self._hook],
            "retries": 3,
            "fragment_retries": 3,
            "socket_timeout": 30,
        }
        if probe:
            opts["skip_download"] = True
        else:
            if not self.var_playlist.get():
                opts["playlist_items"] = "1"
            if self.var_preset.get().startswith("MP4"):
                opts["merge_output_format"] = "mp4"
            if to_mp3:
                opts["postprocessors"] = [
                    {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
                ]
            if self.var_sub.get():
                opts.update({
                    "writesubtitles": True,
                    "writeautomaticsub": True,
                    "subtitleslangs": ["zh-Hans", "zh-CN", "zh", "en"],
                    "convertsubtitles": {"to": "srt"},
                })
            if self.var_thumb.get():
                opts.update({"writethumbnail": True, "postprocessors": (opts.get("postprocessors") or []) + [
                    {"key": "EmbedThumbnail"}]})
        browser = dict(BROWSER_CHOICES).get(self.var_browser.get())
        if browser and not probe:
            opts["cookiesfrombrowser"] = (browser,)
        extra = self.var_extra.get().strip()
        if extra:
            try:
                import shlex
                merged = dict(yt_dlp.parse_options(shlex.split(extra)).ydl_opts)
                merged.pop("urls", None)
                merged.update(opts)  # 界面设置优先，避免被高级参数覆盖关键项
                opts = merged
            except Exception as exc:
                self._log("  高级参数未能生效（%s）" % exc, "err")
        return opts

    # ---------- 进度回调（工作线程） ----------
    def _hook(self, d):
        if self.cancel_event.is_set():
            raise yt_dlp.utils.DownloadCancelled("用户取消")
        status = d.get("status")
        if status == "downloading":
            done = d.get("downloaded_bytes") or 0
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            pct = (done * 100.0 / total) if total else 0.0
            speed = d.get("speed") or 0
            eta = d.get("eta")
            line = "%s / %s   %s/s" % (_human(done), _human(total), _human(speed)) if total else _human(done) + "…"
            if eta is not None:
                line += "   剩余 %d:%02d" % (eta // 60, eta % 60)
            self.q.put(("progress", pct, line))
        elif status == "finished":
            self.q.put(("progress", 100, "下载完成，处理中…"))

    # ---------- 启动任务 ----------
    def _start(self, probe=False):
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("提示", "已有任务在进行中，请先等待或取消。")
            return
        urls = [u.strip() for u in self.txt_urls.get("1.0", "end").replace("\r", "").split("\n") if u.strip()]
        if not urls:
            messagebox.showwarning("提示", "请先粘贴至少一个视频链接。")
            return
        outdir = self.var_dir.get().strip() or DEFAULT_DIR
        try:
            os.makedirs(outdir, exist_ok=True)
        except Exception as exc:
            messagebox.showerror("保存位置不可用", str(exc))
            return
        self._save_config()
        self.cancel_event.clear()
        self.bar["value"] = 0
        self.btn_start["state"] = "disabled"
        self.btn_probe["state"] = "disabled"
        self.btn_cancel["state"] = "normal"
        self.var_status.set("查询中…" if probe else "准备下载…")
        self.worker = threading.Thread(target=self._run, args=(urls, outdir, probe), daemon=True)
        self.worker.start()

    def _run(self, urls, outdir, probe):
        ok, fail = 0, 0
        total_n = len(urls)
        for idx, url in enumerate(urls, 1):
            if self.cancel_event.is_set():
                break
            prefix = "[%d/%d]" % (idx, total_n)
            self.q.put(("log", "%s %s" % (prefix, url), "info"))
            try:
                opts = self._build_opts(outdir, probe)
                with yt_dlp.YoutubeDL(opts) as ydl:
                    if probe:
                        info = ydl.extract_info(url, download=False)
                        for item in _flatten(info):
                            dur = item.get("duration")
                            self.q.put(("log", "  %s%s" % (
                                item.get("title") or "(无标题)",
                                "   时长 %s" % _fmt_dur(dur) if dur else ""), "info"))
                            if item.get("uploader"):
                                self.q.put(("log", "  来源：%s" % item["uploader"], None))
                            if item.get("webpage_url"):
                                self.q.put(("log", "  %s" % item["webpage_url"], None))
                    else:
                        ret = ydl.download([url])
                        if ret == 0 or ret is None:
                            self.q.put(("log", "  已保存到 %s" % outdir, "ok"))
                    ok += 1
                    self.q.put(("progress", 100 if not probe else 0, ""))
            except yt_dlp.utils.DownloadCancelled:
                self.q.put(("log", "  已取消", "err"))
                fail += 1
                break
            except Exception as exc:
                fail += 1
                msg = str(exc)
                self.q.put(("log", "  失败：%s" % (msg[:400] or exc.__class__.__name__), "err"))
                if "ffmpeg" in msg.lower():
                    self.q.put(("log", "  提示：需要 ffmpeg 才能合并/转码，请确认已安装并加入 PATH", "err"))
                if len(msg) > 300:
                    self.q.put(("log", traceback.format_exc()[-1200:], None))
            self.q.put(("bar_reset", None, None))
        done_text = "完成：成功 %d，失败 %d" % (ok, fail) if not probe else ("查询完成" if not self.cancel_event.is_set() else "已取消查询")
        self.q.put(("finish", done_text, self.cancel_event.is_set()))

    # ---------- 队列消费（主线程） ----------
    def _drain_queue(self):
        try:
            while True:
                kind = self.q.get_nowait()
                what, a, b = kind
                if what == "log":
                    self._append_log(a, b)
                elif what == "progress":
                    self.bar["value"] = max(0, min(100, a))
                    if a > 0:
                        self.var_status.set("下载中 %.1f%%" % a)
                    if b:
                        self.var_progress_text.set(b)
                elif what == "bar_reset":
                    self.bar["value"] = 0
                    self.var_progress_text.set("")
                elif what == "finish":
                    self.var_status.set(a)
                    self.var_progress_text.set("")
                    self.bar["value"] = 100 if "成功" in a and "失败 0" in a else self.bar["value"]
                    self.btn_start["state"] = "normal"
                    self.btn_probe["state"] = "normal"
                    self.btn_cancel["state"] = "disabled"
        except queue.Empty:
            pass
        self.root.after(120, self._drain_queue)

    def _append_log(self, msg, tag):
        self.txt_log["state"] = "normal"
        self.txt_log.insert("end", msg + "\n", tag or ())
        self.txt_log.see("end")
        self.txt_log["state"] = "disabled"


def _human(n):
    if not n:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    n = float(n)
    while n >= 1024 and i < len(units) - 1:
        n /= 1024.0
        i += 1
    return ("%.1f %s" % (n, units[i])) if i else ("%d %s" % (n, units[i]))


def _fmt_dur(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def _flatten(info):
    out = []
    if not info:
        return out
    if info.get("_type") == "playlist":
        for e in info.get("entries") or []:
            if e:
                out.append(e)
    else:
        out.append(info)
    return out


def _selftest():
    root = tk.Tk()
    app = DownloaderApp(root)
    app._log("selftest ok", "ok")
    root.update_idletasks()
    root.update()
    opts = app._build_opts(DEFAULT_DIR)
    assert "format" in opts
    root.destroy()
    print("SELFTEST PASS")


def main():
    if "--selftest" in sys.argv:
        _selftest()
        return
    root = tk.Tk()
    DownloaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
