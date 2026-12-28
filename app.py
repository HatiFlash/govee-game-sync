"""Govee Game Sync - desktop UI.

Discover lights, pick a monitor, calibrate/lay out segments, tune the feel, and
Start/Stop the screen sync - all in one window. Built on Tkinter so it packages
into a single EXE with no extra runtime dependencies.
"""
import logging
import logging.handlers
import os
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox

from engine import SyncEngine, config_path, generate_segments

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_NAME = "GoveeGameSync"


def _autostart_command():
    """Command line registered in the Windows Run key (starts hidden in the tray)."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --autostart'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    exe = pyw if os.path.exists(pyw) else sys.executable
    return f'"{exe}" "{os.path.abspath(__file__)}" --autostart'


def autostart_enabled():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
            winreg.QueryValueEx(k, _RUN_NAME)
        return True
    except Exception:
        return False


def set_autostart(enabled):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, _RUN_NAME, 0, winreg.REG_SZ, _autostart_command())
        else:
            try:
                winreg.DeleteValue(k, _RUN_NAME)
            except FileNotFoundError:
                pass


def _resource(name):
    """Path to a bundled resource, whether running from source or a PyInstaller EXE."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Govee Game Sync")
        self.geometry("520x710")
        self.minsize(480, 670)
        try:
            self.iconbitmap(_resource("icon.ico"))
        except Exception:
            pass

        self.engine = SyncEngine()
        self.monitors = self.engine.list_monitors()
        self.device_ip = self.engine.cfg["devices"][0]["ip"] if self.engine.cfg["devices"] else None
        self.device_sku = self.engine.cfg["devices"][0].get("sku") if self.engine.cfg["devices"] else None

        self._build()
        self._load_into_widgets()
        self._poll_preview()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── layout ──────────────────────────────────────────────────────────────
    def _build(self):
        pad = dict(padx=10, pady=6)

        # Status + Start/Stop
        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        self.status_var = tk.StringVar(value="Stopped")
        ttk.Label(top, textvariable=self.status_var, font=("Segoe UI", 11, "bold")).pack(side="left")
        self.start_btn = ttk.Button(top, text="Start", command=self.on_start)
        self.start_btn.pack(side="right")
        self.stop_btn = ttk.Button(top, text="Stop", command=self.on_stop, state="disabled")
        self.stop_btn.pack(side="right", padx=6)

        # Launch at Windows startup (hidden in the tray, sync starts by itself)
        self.autostart_var = tk.BooleanVar(value=autostart_enabled())
        ttk.Checkbutton(self, text="Launch at Windows startup (starts in the tray and syncs automatically)",
                        variable=self.autostart_var, command=self._toggle_autostart).pack(anchor="w", padx=10)
        if self.autostart_var.get():
            try:
                set_autostart(True)   # refresh the path if the EXE was moved
            except Exception:
                pass

        # Mode selector (Screen sync vs iRacing telemetry)
        modef = ttk.Frame(self)
        modef.pack(fill="x", **pad)
        ttk.Label(modef, text="Mode:").pack(side="left")
        init_mode = "iracing" if self.engine.cfg.get("mode") == "iracing" else "segments"
        self.mode_var = tk.StringVar(value=init_mode)
        ttk.Radiobutton(modef, text="Screen sync", value="segments",
                        variable=self.mode_var).pack(side="left", padx=8)
        ttk.Radiobutton(modef, text="iRacing", value="iracing",
                        variable=self.mode_var).pack(side="left", padx=8)

        # Devices
        dev = ttk.LabelFrame(self, text="1. Lights & monitor")
        dev.pack(fill="x", **pad)
        self.device_var = tk.StringVar(value="(not set)")
        ttk.Button(dev, text="Discover lights", command=self.on_discover).grid(row=0, column=0, padx=8, pady=6, sticky="w")
        ttk.Label(dev, textvariable=self.device_var).grid(row=0, column=1, sticky="w")
        ttk.Label(dev, text="Capture monitor:").grid(row=1, column=0, padx=8, pady=6, sticky="w")
        self.monitor_combo = ttk.Combobox(dev, state="readonly", values=self._monitor_labels(), width=34)
        self.monitor_combo.grid(row=1, column=1, sticky="w")

        # Segments / layout
        seg = ttk.LabelFrame(self, text="2. Segments & layout")
        seg.pack(fill="x", **pad)
        ttk.Label(seg, text="Total segments:").grid(row=0, column=0, padx=8, pady=4, sticky="w")
        self.count_var = tk.IntVar(value=max(1, self.engine.segment_count() or 6))
        ttk.Spinbox(seg, from_=1, to=10, textvariable=self.count_var, width=6).grid(row=0, column=1, sticky="w")

        ttk.Label(seg, text="Test a segment:").grid(row=1, column=0, padx=8, pady=4, sticky="w")
        test = ttk.Frame(seg)
        test.grid(row=1, column=1, sticky="w")
        self.test_var = tk.IntVar(value=0)
        ttk.Spinbox(test, from_=0, to=9, textvariable=self.test_var, width=5).pack(side="left")
        ttk.Button(test, text="Light it (white)", command=self.on_light_segment).pack(side="left", padx=6)

        ttk.Label(seg, text="Left-to-right order:").grid(row=2, column=0, padx=8, pady=4, sticky="w")
        self.order_var = tk.StringVar(value="0,1,2,3,4,5")
        ttk.Entry(seg, textvariable=self.order_var, width=24).grid(row=2, column=1, sticky="w")
        ttk.Label(seg, text="(segment indexes, screen-left first)", foreground="#666").grid(row=3, column=1, sticky="w")

        self.y_scale = self._slider(seg, "Strip top (y)", 0.0, 1.0, 0.60, row=4)
        self.h_scale = self._slider(seg, "Strip height", 0.05, 1.0, 0.40, row=5)
        ttk.Button(seg, text="Apply layout", command=self.on_generate).grid(row=6, column=1, sticky="w", pady=6)

        # Feel / settings
        st = ttk.LabelFrame(self, text="3. Feel")
        st.pack(fill="x", **pad)
        self.bright_scale = self._slider(st, "Brightness", 1, 100, 90, row=0, integer=True)
        self.smooth_scale = self._slider(st, "Smoothing", 0.0, 0.95, 0.5, row=1)
        self.sat_scale = self._slider(st, "Saturation", 1.0, 2.5, 1.3, row=2)
        self.fps_scale = self._slider(st, "FPS", 5, 60, 30, row=3, integer=True)

        # Preview
        pv = ttk.LabelFrame(self, text="Live preview")
        pv.pack(fill="x", **pad)
        self.canvas = tk.Canvas(pv, height=42, bg="#111", highlightthickness=0)
        self.canvas.pack(fill="x", padx=8, pady=8)

        ttk.Button(self, text="Save settings", command=self.on_save).pack(pady=8)

    def _slider(self, parent, label, lo, hi, default, row, integer=False):
        ttk.Label(parent, text=label + ":").grid(row=row, column=0, padx=8, pady=4, sticky="w")
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=1, sticky="w")
        var = tk.DoubleVar(value=default)
        val_lbl = ttk.Label(frame, width=6)
        scale = ttk.Scale(frame, from_=lo, to=hi, variable=var, length=240,
                          command=lambda _v: val_lbl.config(text=(f"{int(var.get())}" if integer else f"{var.get():.2f}")))
        scale.pack(side="left")
        val_lbl.pack(side="left", padx=6)
        def refresh():
            val_lbl.config(text=(f"{int(var.get())}" if integer else f"{var.get():.2f}"))
        refresh()
        scale._var = var
        scale._integer = integer
        scale._refresh = refresh
        return scale

    def _monitor_labels(self):
        labels = []
        for i, m in enumerate(self.monitors):
            tag = "All monitors" if i == 0 else f"Monitor {i}"
            labels.append(f"{tag}  [{i}]  {m['width']}x{m['height']}")
        return labels

    # ── load/save between widgets and config ───────────────────────────────
    def _load_into_widgets(self):
        cfg = self.engine.cfg
        if self.device_ip:
            self.device_var.set(f"{self.device_ip}" + (f" ({self.device_sku})" if self.device_sku else ""))
        idx = int(cfg.get("monitor", 1))
        if 0 <= idx < len(self.monitors):
            self.monitor_combo.current(idx)
        self.bright_scale._var.set(cfg.get("brightness", 90))
        self.smooth_scale._var.set(cfg.get("smoothing", 0.5))
        self.sat_scale._var.set(cfg.get("saturation", 1.3))
        self.fps_scale._var.set(cfg.get("fps", 30))
        self.y_scale._var.set(cfg.get("segment_y", 0.60))
        self.h_scale._var.set(cfg.get("segment_h", 0.40))
        for s in (self.bright_scale, self.smooth_scale, self.sat_scale, self.fps_scale, self.y_scale, self.h_scale):
            s._refresh()
        # set order from existing segments if present
        segs = cfg["devices"][0]["segments"] if cfg["devices"] and cfg["devices"][0].get("segments") else None
        if segs:
            order = sorted(range(len(segs)), key=lambda i: segs[i]["x"])
            self.order_var.set(",".join(str(i) for i in order))

    def _widgets_to_cfg(self):
        cfg = self.engine.cfg
        cfg["mode"] = self.mode_var.get()
        cfg["monitor"] = self.monitor_combo.current() if self.monitor_combo.current() >= 0 else 1
        cfg["brightness"] = int(self.bright_scale._var.get())
        cfg["smoothing"] = round(float(self.smooth_scale._var.get()), 2)
        cfg["saturation"] = round(float(self.sat_scale._var.get()), 2)
        cfg["fps"] = int(self.fps_scale._var.get())
        cfg["segment_y"] = round(float(self.y_scale._var.get()), 3)
        cfg["segment_h"] = round(float(self.h_scale._var.get()), 3)

    def _parse_order(self, count):
        try:
            order = [int(x) for x in self.order_var.get().replace(" ", "").split(",") if x != ""]
        except ValueError:
            order = list(range(count))
        return order or list(range(count))

    # ── actions ─────────────────────────────────────────────────────────────
    def on_discover(self):
        self.device_var.set("Scanning...")
        self.update_idletasks()
        result = {}

        def work():
            result["devices"] = self.engine.discover_devices()

        t = threading.Thread(target=work, daemon=True)
        t.start()
        self.after(100, lambda: self._finish_discover(t, result))

    def _finish_discover(self, t, result):
        if t.is_alive():
            self.after(100, lambda: self._finish_discover(t, result))
            return
        devices = result.get("devices", [])
        if not devices:
            self.device_var.set("No lights found")
            messagebox.showwarning("No lights found",
                                   "Enable 'LAN Control' on the light in the Govee Home app, and make sure this PC is on the same network.")
            return
        d = devices[0]
        self.device_ip, self.device_sku = d["ip"], d.get("sku")
        self.device_var.set(f"{self.device_ip} ({self.device_sku})" + (f"  +{len(devices)-1} more" if len(devices) > 1 else ""))

    def _ensure_device(self):
        if not self.device_ip:
            messagebox.showinfo("Discover first", "Click 'Discover lights' first.")
            return False
        return True

    def on_light_segment(self):
        if not self._ensure_device():
            return
        self._ensure_cfg_device()
        self.engine.light_one_segment(self.test_var.get(), self.count_var.get())

    def _ensure_cfg_device(self):
        cfg = self.engine.cfg
        if not cfg["devices"]:
            cfg["devices"] = [{"ip": self.device_ip, "sku": self.device_sku, "segments": []}]
        else:
            cfg["devices"][0]["ip"] = self.device_ip
            cfg["devices"][0]["sku"] = self.device_sku

    def on_generate(self):
        if not self._ensure_device():
            return
        count = self.count_var.get()
        order = self._parse_order(count)
        y = float(self.y_scale._var.get())
        h = float(self.h_scale._var.get())
        segs = generate_segments(count, order, y, h)
        self._ensure_cfg_device()
        self.engine.cfg["devices"][0]["segments"] = segs
        self._widgets_to_cfg()
        self.engine.save()
        messagebox.showinfo("Layout applied", f"{count} segments mapped and saved.")

    def on_save(self):
        self._widgets_to_cfg()
        self._ensure_cfg_device()
        self.engine.save()
        messagebox.showinfo("Saved", "Settings saved.")

    def on_start(self):
        if not self._ensure_device():
            return
        if not (self.engine.cfg["devices"] and self.engine.cfg["devices"][0].get("segments")):
            messagebox.showinfo("Set up layout", "Click 'Apply layout' first to map your segments.")
            return
        self._widgets_to_cfg()
        self.engine.save()
        self.engine.start()
        if self.engine.error:
            messagebox.showerror("Could not start", self.engine.error)
            return
        self._running_intent = True
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.status_var.set("Running")

    def on_stop(self):
        self._running_intent = False
        self.engine.stop()
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self.status_var.set("Stopped")

    # ── preview loop ────────────────────────────────────────────────────────
    def _poll_preview(self):
        self.canvas.delete("all")
        colors = []
        if self.device_ip and self.device_ip in self.engine.preview:
            colors = self.engine.preview[self.device_ip]
        if colors:
            w = self.canvas.winfo_width() or 480
            seg_w = w / len(colors)
            for i, (r, g, b) in enumerate(colors):
                self.canvas.create_rectangle(i * seg_w, 0, (i + 1) * seg_w, 42,
                                             fill=f"#{r:02x}{g:02x}{b:02x}", width=0)
        # Mirror the live engine status (e.g. "paused (screen locked)") while running.
        if getattr(self, "_running_intent", False) and self.engine.is_running:
            self.status_var.set(self.engine.status.capitalize())
        # Only a real failure (engine actually stopped with an error) raises a dialog.
        if self.engine.error and self.engine.is_running is False and getattr(self, "_running_intent", False):
            self.on_stop()
            messagebox.showerror("Sync error", self.engine.error)
        self.after(120, self._poll_preview)

    def _toggle_autostart(self):
        try:
            set_autostart(self.autostart_var.get())
        except Exception as e:
            self.autostart_var.set(autostart_enabled())
            messagebox.showerror("Autostart", f"Could not change the startup setting: {e}")

    def _on_close(self):
        try:
            self.engine.stop()
        finally:
            self.destroy()


class TrayIcon:
    """Notification-area icon (the hidden-icons menu next to the clock).

    Closing the window hides it here; "Quitter" really exits. pystray runs on
    its own thread, so its callbacks only push requests onto a queue that the
    Tk main loop drains.
    """

    def __init__(self, app):
        import queue
        import pystray
        from PIL import Image
        self.app = app
        self.q = queue.Queue()
        menu = pystray.Menu(
            pystray.MenuItem("Afficher", lambda *_: self.q.put("show"), default=True),
            pystray.MenuItem(lambda _: "Arrêter la synchro" if app.engine.is_running else "Démarrer la synchro",
                             lambda *_: self.q.put("toggle")),
            pystray.MenuItem("Quitter", lambda *_: self.q.put("quit")),
        )
        self.icon = pystray.Icon("GoveeGameSync", Image.open(_resource("icon.ico")), "Govee Game Sync", menu)
        self.icon.run_detached()
        app.protocol("WM_DELETE_WINDOW", app.withdraw)   # X = hide to tray
        app.after(200, self._drain)

    def _drain(self):
        while not self.q.empty():
            cmd = self.q.get()
            if cmd == "show":
                self.app.deiconify(); self.app.lift(); self.app.focus_force()
            elif cmd == "toggle":
                self.app.on_stop() if self.app.engine.is_running else self.app.on_start()
            elif cmd == "quit":
                self.icon.stop()
                self.app._on_close()
                return
        self.app.after(200, self._drain)


def _setup_log():
    """Small log next to config.json: which capture is used, and why it changed."""
    try:
        path = os.path.join(os.path.dirname(config_path()), "govee-sync.log")
        h = logging.handlers.RotatingFileHandler(path, maxBytes=200_000, backupCount=1, encoding="utf-8")
    except OSError:
        return
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger = logging.getLogger("govee")
    logger.addHandler(h)
    logger.setLevel(logging.INFO)


if __name__ == "__main__":
    _setup_log()
    app = App()
    try:
        tray = TrayIcon(app)
    except Exception:
        tray = None   # no tray available: behave like the original app
    if "--autostart" in sys.argv:
        # Launched at Windows logon: no window / no taskbar button, only the
        # tray icon; start syncing once the network has had time to come up.
        if tray:
            app.withdraw()
        else:
            app.iconify()
        app.after(15000, app.on_start)
    app.mainloop()
