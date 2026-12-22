import argparse
import ctypes
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from opendota_cache import OpenDotaCache

GSI_HOST = "127.0.0.1"
GSI_PORT = 3000
BASE_W = 1920.0
BASE_H = 1080.0
BENCHMARK_MINUTE = 30.0

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_FRAMECHANGED = 0x0020
VK_F7 = 0x76
VK_F8 = 0x77
VK_F9 = 0x79

GSI_CONFIG_CONTENT = """"Dota2PlusOverlay Configuration"
{
    "uri"           "http://127.0.0.1:3000/"
    "timeout"       "5.0"
    "buffer"        "0.5"
    "throttle"      "0.5"
    "heartbeat"     "10.0"
    "data"
    {
        "provider"      "1"
        "map"           "1"
        "player"        "1"
        "hero"          "1"
        "abilities"     "1"
        "items"         "1"
    }
}
"""


def install_gsi_config() -> Optional[str]:
    candidates = [
        r"C:\Program Files (x86)\Steam\steamapps\common\dota 2 beta\game\dota\cfg\gamestate_integration",
        r"D:\SteamLibrary\steamapps\common\dota 2 beta\game\dota\cfg\gamestate_integration",
        r"E:\SteamLibrary\steamapps\common\dota 2 beta\game\dota\cfg\gamestate_integration",
        r"C:\SteamLibrary\steamapps\common\dota 2 beta\game\dota\cfg\gamestate_integration",
    ]
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                steam_path, _ = winreg.QueryValueEx(key, "SteamPath")
                if steam_path:
                    candidates.insert(
                        0,
                        os.path.join(
                            os.path.normpath(steam_path),
                            "steamapps", "common", "dota 2 beta", "game", "dota", "cfg", "gamestate_integration",
                        ),
                    )
        except Exception:
            pass

    for folder in candidates:
        parent_cfg = os.path.dirname(folder)
        if os.path.isdir(parent_cfg):
            try:
                os.makedirs(folder, exist_ok=True)
                cfg_path = os.path.join(folder, "gamestate_integration_dotaplus.cfg")
                with open(cfg_path, "w", encoding="utf-8") as f:
                    f.write(GSI_CONFIG_CONTENT)
                return cfg_path
            except Exception:
                continue
    return None


def set_window_click_through(widget: QWidget, enabled: bool) -> None:
    if sys.platform != "win32":
        widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, enabled)
        return
    hwnd = int(widget.winId())
    user32 = ctypes.windll.user32
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    if enabled:
        new_style = style | WS_EX_LAYERED | WS_EX_TRANSPARENT
    else:
        new_style = (style | WS_EX_LAYERED) & ~WS_EX_TRANSPARENT
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
    user32.SetWindowPos(
        hwnd, 0, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED
    )


def scale_divine_goals(divine: Dict[str, int], clock_time: int) -> Dict[str, int]:
    if clock_time <= 0:
        return {"kills": 0, "deaths": 0, "assists": 0, "lh": 0, "dn": 0, "nw": 0}
    minutes = max(1.0, clock_time / 60.0)
    ratio = minutes / BENCHMARK_MINUTE
    farm_ratio = (ratio ** 1.12) if ratio < 1.0 else ratio

    return {
        "kills": max(0, int(round(divine.get("kills", 7) * ratio))),
        "deaths": max(0, int(round(divine.get("deaths", 4) * ratio))),
        "assists": max(0, int(round(divine.get("assists", 10) * ratio))),
        "lh": max(1, int(round(divine.get("lh", 195) * farm_ratio))),
        "dn": max(0, int(round(divine.get("dn", 10) * min(1.3, ratio * 1.25)))),
        "nw": max(600, int(round(divine.get("nw", 16000) * farm_ratio))),
    }

def compute_objective_timers(clock_time: int) -> List[Tuple[str, int, bool]]:
    t = max(0, int(clock_time))
    lotus_in = (((t // 180) + 1) * 180) - t
    wisdom_in = (((t // 420) + 1) * 420) - t

    if t < 120:
        rune_label, rune_in = "Руна воды", 120 - t
    elif t < 240:
        rune_label, rune_in = "Руна воды", 240 - t
    elif t < 360:
        rune_label, rune_in = "Активная руна", 360 - t
    else:
        rune_label, rune_in = "Активная руна", (((t // 120) + 1) * 120) - t

    return [
        ("Лотос", lotus_in, lotus_in <= 20),
        (rune_label, rune_in, rune_in <= 20),
        ("Руна мудрости", wisdom_in, wisdom_in <= 20),
    ]


def format_countdown(seconds: int) -> str:
    if seconds <= 0:
        return "В игре"
    m, s = divmod(seconds, 60)
    return f"{m:02d}:{s:02d}"



def load_item_costs() -> Dict[str, int]:
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "item_costs.json")
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


ITEM_COSTS: Dict[str, int] = load_item_costs()


def estimate_net_worth(player: Dict, items: Dict) -> int:
    if "net_worth" in player and int(player.get("net_worth", 0) or 0) > 0:
        return int(player["net_worth"])
    gold = int(player.get("gold", 0) or 0)
    if not isinstance(items, dict):
        return gold
    inv_cost = 0
    for slot_key, item in items.items():
        if not isinstance(item, dict):
            continue
        if not (slot_key.startswith("slot") or slot_key.startswith("stash")):
            continue
        name = item.get("name", "")
        if not name or name == "empty":
            continue
        inv_cost += int(ITEM_COSTS.get(name, 0))
    return gold + inv_cost


def fmt_space(n: int) -> str:
    return f"{n:,}".replace(",", " ")


class GSIHandler(BaseHTTPRequestHandler):
    callback = None

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body.decode("utf-8"))
            if callable(self.callback):
                self.callback(payload)
        except json.JSONDecodeError:
            pass
        self.send_response(200)
        self.end_headers()

    def log_message(self, format: str, *args) -> None:
        return


def create_overlay_flags() -> Qt.WindowType:
    return (
        Qt.WindowType.FramelessWindowHint
        | Qt.WindowType.WindowStaysOnTopHint
        | Qt.WindowType.Tool
    )


class DotaPanel(QWidget):
    """Панель в стиле оригинального Dota Plus (без жёстких рамок)."""
    def __init__(self, width: int, height: int, x: int, y: int, borderless: bool = True):
        super().__init__()
        self.draggable = False
        self.unlocked = False
        self.borderless = borderless
        self._drag_offset = QPoint()
        self.setWindowFlags(create_overlay_flags())
        self.setWindowOpacity(0.86)
        self.setGeometry(x, y, width, height)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        if self.borderless:
            grad = QLinearGradient(0, 0, w, h)
            grad.setColorAt(0.0, QColor(36, 48, 64, 215))
            grad.setColorAt(0.65, QColor(32, 46, 68, 210))
            grad.setColorAt(1.0, QColor(24, 34, 52, 200))
            painter.setBrush(grad)
            if self.unlocked:
                painter.setPen(QPen(QColor("#00BCD4"), 2.0))
                painter.drawRect(QRectF(1, 1, w - 2, h - 2))
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRect(QRectF(0, 0, w, h))
        else:
            grad = QLinearGradient(0, 0, 0, h)
            grad.setColorAt(0.0, QColor(26, 38, 52, 215))
            grad.setColorAt(1.0, QColor(16, 24, 34, 205))
            painter.setBrush(grad)
            border_color = QColor("#00BCD4") if self.unlocked else QColor(110, 134, 160, 130)
            painter.setPen(QPen(border_color, 2.0 if self.unlocked else 1.0))
            painter.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 3, 3)

        painter.end()

    def mousePressEvent(self, event) -> None:
        if self.draggable and event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self.draggable and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()


class DotaPlusIconWidget(QWidget):
    """Золотой шестиугольник с плюсом, как в оригинальном Dota Plus."""
    def __init__(self, size: int = 16):
        super().__init__()
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = float(min(self.width(), self.height()))
        cx, cy = s / 2.0, s / 2.0
        r = s * 0.44
        pts = [
            QPointF(cx, cy - r),
            QPointF(cx + r * 0.88, cy - r * 0.48),
            QPointF(cx + r * 0.88, cy + r * 0.48),
            QPointF(cx, cy + r),
            QPointF(cx - r * 0.88, cy + r * 0.48),
            QPointF(cx - r * 0.88, cy - r * 0.48),
        ]
        p.setBrush(QColor(30, 34, 40, 220))
        p.setPen(QPen(QColor("#D8B454"), 1.6))
        p.drawPolygon(QPolygonF(pts))
        p.setPen(QPen(QColor("#F0C85A"), 2.0))
        arm = s * 0.2
        p.drawLine(QPointF(cx - arm, cy), QPointF(cx + arm, cy))
        p.drawLine(QPointF(cx, cy - arm), QPointF(cx, cy + arm))
        p.end()


class DamageBarWidget(QWidget):
    def __init__(self, height: int = 20):
        super().__init__()
        self.phys = 42
        self.mag = 51
        self.pure = 7
        self.setFixedHeight(height)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_values(self, phys: int, mag: int, pure: int) -> None:
        total = max(1, phys + mag + pure)
        self.phys = int(round(phys * 100 / total))
        self.mag = int(round(mag * 100 / total))
        self.pure = max(0, 100 - self.phys - self.mag)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        h = float(self.height())
        painter.setBrush(QColor(18, 22, 28, 200))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(QRectF(0, 0, w, h))

        segments: List[Tuple[int, QColor, str]] = [
            (self.phys, QColor("#B72A2A"), f"{self.phys}% физического"),
            (self.mag, QColor("#5692D6"), f"{self.mag}% магического"),
            (self.pure, QColor("#D9AE3A"), f"{self.pure}% чистого"),
        ]
        font = QFont("Segoe UI", max(8, int(h * 0.46)))
        painter.setFont(font)
        fm = painter.fontMetrics()

        cur_x = 0.0
        for pct, color, label in segments:
            if pct <= 0:
                continue
            seg_w = (pct / 100.0) * w
            rect = QRectF(cur_x, 0, seg_w, h)
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRect(rect)

            if seg_w >= 28:
                elided = fm.elidedText(label, Qt.TextElideMode.ElideRight, int(seg_w - 6))
                painter.setPen(QColor("#F4F6F9"))
                painter.drawText(rect.adjusted(3, 0, -2, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
            cur_x += seg_w
        painter.end()


def make_label(text: str, font: QFont, color: str = "#EAECEF", align=None) -> QLabel:
    lbl = QLabel(text)
    lbl.setFont(font)
    if align is not None:
        lbl.setAlignment(align)
    lbl.setStyleSheet(f"color: {color}; background: transparent; border: none;")
    lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    return lbl


class DotaOverlayManager(QWidget):
    gsi_received = pyqtSignal(dict)
    profile_loaded = pyqtSignal(dict)

    def __init__(self, mock_mode: bool = False):
        super().__init__()
        self.mock_mode = mock_mode
        self.cache = OpenDotaCache()
        self.click_through = True
        self.overlay_visible = True
        self.timers_visible = True
        self._last_f7 = False
        self._last_f8 = False
        self._last_f9 = False

        self._last_hero_key = "npc_dota_hero_antimage"
        self._current_profile = self.cache.get_hero_profile(self._last_hero_key, allow_network=False)
        self._clock_time = 0
        self._last_ui_update = 0.0
        self._loading_heroes: set = set()

        cfg_path = install_gsi_config()
        if cfg_path:
            print(f"[GSI] Конфиг установлен: {cfg_path}", flush=True)
        else:
            print("[GSI] Папка Dota 2 не найдена автоматически.", flush=True)

        screen = QApplication.primaryScreen()
        geo = screen.geometry() if screen else None
        sw = geo.width() if geo else 1920
        sh = geo.height() if geo else 1080
        self.sx = sw / BASE_W
        self.sy = sh / BASE_H

        self._init_panels()

        self.gsi_received.connect(self._on_gsi_data)
        self.profile_loaded.connect(self._on_profile_loaded)

        self._hotkey_timer = QTimer(self)
        self._hotkey_timer.timeout.connect(self._poll_hotkeys)
        self._hotkey_timer.start(60)

        self._start_gsi_server()
        self._request_profile_async(self._last_hero_key)
        if self.mock_mode:
            self._start_mock_loop()
        print("Оверлей запущен. F7: таймеры | F8: двигать | F10: статистика", flush=True)

    def _sx(self, val: float) -> int:
        return max(1, int(round(val * self.sx)))

    def _sy(self, val: float) -> int:
        return max(1, int(round(val * self.sy)))

    def _init_panels(self) -> None:
        f_hdr = QFont("Segoe UI", max(8, self._sy(10)))
        f_name = QFont("Segoe UI", max(8, self._sy(10)))
        f_val = QFont("Segoe UI", max(8, self._sy(10)), QFont.Weight.Bold)
        f_goal = QFont("Segoe UI", max(8, self._sy(10)))
        f_arrow = QFont("Segoe UI", max(7, self._sy(9)))
        f_small = QFont("Segoe UI", max(7, self._sy(8)))

        # 1. Панель статистики (визуально как оригинальный Dota Plus)
        top_w, top_h = self._sx(290), self._sy(92)
        top_x, top_y = self._sx(16), self._sy(64)
        self.top_panel = DotaPanel(top_w, top_h, top_x, top_y, borderless=True)
        top_vbox = QVBoxLayout(self.top_panel)
        top_vbox.setContentsMargins(self._sx(8), self._sy(5), self._sx(8), self._sy(5))
        top_vbox.setSpacing(self._sy(2))

        grid = QGridLayout()
        grid.setHorizontalSpacing(self._sx(8))
        grid.setVerticalSpacing(self._sy(1))
        grid.addWidget(make_label("Показатели", f_hdr, "#D2D7DF"), 0, 0)
        grid.addWidget(make_label("", f_hdr), 0, 1)
        grid.addWidget(make_label("Сейчас", f_hdr, "#D2D7DF"), 0, 2)
        grid.addWidget(make_label("Цель", f_hdr, "#D2D7DF"), 0, 3)

        self._stat_rows: Dict[str, Tuple[QLabel, QLabel, QLabel]] = {}
        for idx, (key, title) in enumerate([("kda", "У / С / П"), ("lhdn", "ДК / НО"), ("nw", "ЦЕН")], start=1):
            name_lbl = make_label(title, f_name, "#DDE2E8")
            arrow_lbl = make_label("▼", f_arrow, "#E51C23", Qt.AlignmentFlag.AlignCenter)
            cur_lbl = make_label("-", f_val, "#FFFFFF")
            goal_lbl = make_label("-", f_goal, "#E0E4EA")
            grid.addWidget(name_lbl, idx, 0)
            grid.addWidget(arrow_lbl, idx, 1)
            grid.addWidget(cur_lbl, idx, 2)
            grid.addWidget(goal_lbl, idx, 3)
            self._stat_rows[key] = (arrow_lbl, cur_lbl, goal_lbl)

        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 0)
        grid.setColumnStretch(2, 2)
        grid.setColumnStretch(3, 2)
        top_vbox.addLayout(grid)
        # 2. Отдельное окно таймеров рун и объектов (F7)
        tmr_w, tmr_h = self._sx(230), self._sy(102)
        tmr_x, tmr_y = self._sx(16), top_y + top_h + self._sy(10)
        self.timers_panel = DotaPanel(tmr_w, tmr_h, tmr_x, tmr_y, borderless=False)
        tmr_vbox = QVBoxLayout(self.timers_panel)
        tmr_vbox.setContentsMargins(self._sx(10), self._sy(6), self._sx(10), self._sy(8))
        tmr_vbox.setSpacing(self._sy(3))

        tmr_title_row = QHBoxLayout()
        tmr_title_row.addWidget(make_label("ТАЙМЕРЫ ОБЪЕКТОВ", QFont("Segoe UI", max(7, self._sy(7)), QFont.Weight.Bold), "#D4AF37"))
        tmr_title_row.addStretch()
        tmr_title_row.addWidget(make_label("[F7]", f_small, "#98A9BC", Qt.AlignmentFlag.AlignRight))
        tmr_vbox.addLayout(tmr_title_row)

        self._timers_grid = QGridLayout()
        self._timers_grid.setHorizontalSpacing(self._sx(8))
        self._timers_grid.setVerticalSpacing(self._sy(2))
        self._timer_rows: List[Tuple[QLabel, QLabel]] = []
        for idx in range(3):
            name_lbl = make_label("-", f_small, "#C8D3DF")
            time_lbl = make_label("--:--", f_val, "#FFFFFF", Qt.AlignmentFlag.AlignRight)
            self._timers_grid.addWidget(name_lbl, idx, 0)
            self._timers_grid.addWidget(time_lbl, idx, 1)
            self._timer_rows.append((name_lbl, time_lbl))
        tmr_vbox.addLayout(self._timers_grid)

        self._all_panels = [self.top_panel, self.timers_panel]
        self.top_panel.show()
        self.timers_panel.show()
        self._apply_click_through()

        self._render_stats(4, 3, 4, 305, 2, 13950, self._current_profile["divine"])
        self._render_timers(self._clock_time)

    def _apply_click_through(self) -> None:
        for panel in self._all_panels:
            panel.draggable = not self.click_through
            panel.unlocked = not self.click_through
            panel.setCursor(Qt.CursorShape.ArrowCursor if self.click_through else Qt.CursorShape.SizeAllCursor)
            panel.update()
            set_window_click_through(panel, self.click_through)

    def _poll_hotkeys(self) -> None:
        if sys.platform != "win32":
            return
        get_key = ctypes.windll.user32.GetAsyncKeyState
        f7_down = bool(get_key(VK_F7) & 0x8000)
        f8_down = bool(get_key(VK_F8) & 0x8000)
        f9_down = bool(get_key(VK_F9) & 0x8000)

        if f7_down and not self._last_f7:
            self.timers_visible = not self.timers_visible
            self.timers_panel.setVisible(self.timers_visible)

        if f8_down and not self._last_f8:
            self.click_through = not self.click_through
            self._apply_click_through()

        if f9_down and not self._last_f9:
            self.overlay_visible = not self.overlay_visible
            self.top_panel.setVisible(self.overlay_visible)

        self._last_f7 = f7_down
        self._last_f8 = f8_down
        self._last_f9 = f9_down

    def _request_profile_async(self, hero_key: str) -> None:
        if hero_key in self._loading_heroes:
            return
        self._loading_heroes.add(hero_key)

        def worker() -> None:
            try:
                profile = self.cache.get_hero_profile(hero_key, allow_network=True)
                self.profile_loaded.emit(profile)
            finally:
                self._loading_heroes.discard(hero_key)

        threading.Thread(target=worker, daemon=True).start()

    def _on_profile_loaded(self, profile: Dict) -> None:
        if profile.get("hero_key") == self._last_hero_key:
            self._current_profile = profile

    def _set_row(self, key: str, good: bool, current_txt: str, goal_txt: str) -> None:
        arrow_lbl, cur_lbl, goal_lbl = self._stat_rows[key]
        arrow_lbl.setText("▲" if good else "▼")
        arrow_color = "#54B948" if good else "#E51C23"
        arrow_lbl.setStyleSheet(f"color: {arrow_color}; background: transparent; border: none;")
        cur_lbl.setText(current_txt)
        goal_lbl.setText(goal_txt)

    def _render_stats(self, k: int, d: int, a: int, lh: int, dn: int, nw: int, divine: Dict[str, int]) -> None:
        scaled = scale_divine_goals(divine, self._clock_time)
        kda_score = (k + a) / max(1, d)
        goal_kda_score = (scaled["kills"] + scaled["assists"]) / max(1, scaled["deaths"])

        self._set_row("kda", kda_score >= goal_kda_score, f"{k} / {d} / {a}", f"{scaled['kills']} / {scaled['deaths']} / {scaled['assists']}")
        self._set_row("lhdn", lh >= scaled["lh"], f"{lh} / {dn}", f"{scaled['lh']} / {scaled['dn']}")
        self._set_row("nw", nw >= scaled["nw"], fmt_space(nw), fmt_space(scaled["nw"]))

    def _render_timers(self, clock_time: int) -> None:
        items = compute_objective_timers(clock_time)
        for idx, (label, secs, alert) in enumerate(items[:len(self._timer_rows)]):
            name_lbl, time_lbl = self._timer_rows[idx]
            prefix = "◆ " if alert else ""
            name_lbl.setText(f"{prefix}{label}")
            time_lbl.setText(format_countdown(secs))
            if alert:
                name_lbl.setStyleSheet("color: #FFD54F; font-weight: bold; background: transparent; border: none;")
                time_lbl.setStyleSheet("color: #FFD54F; font-weight: bold; background: transparent; border: none;")
            else:
                name_lbl.setStyleSheet("color: #C8D3DF; background: transparent; border: none;")
                time_lbl.setStyleSheet("color: #EAECEF; background: transparent; border: none;")

    def _on_gsi_data(self, payload: Dict) -> None:
        now = time.monotonic()
        if now - self._last_ui_update < 0.5:
            return
        self._last_ui_update = now
        map_data = payload.get("map", {})
        player = payload.get("player", {})
        hero = payload.get("hero", {})

        if "clock_time" in map_data:
            self._clock_time = int(map_data.get("clock_time", 0))

        hero_name = hero.get("name") or player.get("hero_name") or self._last_hero_key
        if hero_name != self._last_hero_key:
            self._last_hero_key = hero_name
            self._request_profile_async(hero_name)

        self._render_stats(
            int(player.get("kills", 0)),
            int(player.get("deaths", 0)),
            int(player.get("assists", 0)),
            int(player.get("last_hits", 0)),
            int(player.get("denies", 0)),
            estimate_net_worth(player, payload.get("items", {})),
            self._current_profile["divine"],
        )
        self._render_timers(self._clock_time)
    def _start_gsi_server(self) -> None:
        GSIHandler.callback = self.gsi_received.emit
        server = HTTPServer((GSI_HOST, GSI_PORT), GSIHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()

    def _start_mock_loop(self) -> None:
        def mock_worker() -> None:
            samples = [
                {
                    "map": {"game_state": "DOTA_GAMERULES_STATE_GAME_IN_PROGRESS", "clock_time": 1200},
                    "hero": {"name": "npc_dota_hero_antimage"},
                    "player": {"kills": 4, "deaths": 3, "assists": 4, "last_hits": 305, "denies": 2, "net_worth": 13950},
                    "damage_breakdown": {"physical": 42, "magical": 51, "pure": 7},
                },
                {
                    "map": {"game_state": "DOTA_GAMERULES_STATE_GAME_IN_PROGRESS", "clock_time": 405},
                    "hero": {"name": "npc_dota_hero_juggernaut"},
                    "player": {"kills": 4, "deaths": 1, "assists": 3, "last_hits": 68, "denies": 9, "net_worth": 4200},
                    "damage_breakdown": {"physical": 58, "magical": 34, "pure": 8},
                },
            ]
            idx = 0
            while True:
                self.gsi_received.emit(samples[idx % len(samples)])
                idx += 1
                time.sleep(5)

        threading.Thread(target=mock_worker, daemon=True).start()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Dota 2 Plus-style GSI Overlay (RU)")
    parser.add_argument("--mock", action="store_true", help="Тестовые GSI-данные каждые 5 сек")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    app = QApplication(sys.argv)
    manager = DotaOverlayManager(mock_mode=args.mock)
    sys.exit(app.exec())
