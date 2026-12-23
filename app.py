import json
import os
import random
import shutil
import sys
import threading
import time
import urllib.request
import uuid
import webbrowser
import webview

APP_VERSION = "1.1.0"
GITHUB_REPO = "Boyythtb/nsh-auto-piano-pc"

from music_engine import (
    MusicPlayer,
    build_preset_keymap,
    load_midi_file,
    midi_to_name,
    parse_text_sheet,
)
from songs_library import SAMPLE_SONGS
from win_input import (
    GlobalHotkeyListener,
    SCAN_CODES,
    find_game_window,
    focus_game_window,
    is_admin,
    set_window_rect_and_topmost,
    tap_key_combo,
)


def get_app_dir() -> str:
    if hasattr(sys, "_MEIPASS"):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def get_resource_dir() -> str:
    if hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


CONFIG_PATH = os.path.join(get_app_dir(), "config.json")
PLAYLIST_PATH = os.path.join(get_app_dir(), "playlist.json")
SAVED_MIDIS_DIR = os.path.join(get_app_dir(), "saved_midis")


def load_saved_playlist() -> list:
    if os.path.exists(PLAYLIST_PATH):
        try:
            with open(PLAYLIST_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def save_playlist_file(items: list):
    try:
        with open(PLAYLIST_PATH, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def load_config() -> dict:
    default_cfg = {
        "preset": "shift",
        "keymap": build_preset_keymap("shift"),
        "auto_focus": True,
        "auto_fold": True,
        "hold_ms": 28,
        "on_top": False,
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            default_cfg.update(saved)
        except Exception:
            pass
    return default_cfg


def save_config(cfg: dict):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


class AutoPianoApi:
    def __init__(self):
        self._window = None
        self._cfg = load_config()
        self._current_midi_path = None
        self._current_song_meta = None
        self._playlist = load_saved_playlist()
        self._playlist_index = 0 if self._playlist else -1
        self._repeat_mode = "all"  # 'off', 'all', 'one'
        self._shuffle = False
        self._player = MusicPlayer(
            on_progress=self._on_player_progress,
            on_song_finished=self._on_song_finished,
        )
        self._player.set_keymap(self._cfg["keymap"])
        self._player.auto_focus_game = bool(self._cfg.get("auto_focus", True))
        self._player.auto_fold = bool(self._cfg.get("auto_fold", True))
        self._player.hold_ms = float(self._cfg.get("hold_ms", 28))

        self._hotkeys = GlobalHotkeyListener(
            on_toggle_play=self._player.toggle_play_pause,
            on_stop=self._player.stop,
        )
        self._hotkeys.start()

    def set_window(self, window):
        self._window = window

    def _on_player_progress(self, payload: dict):
        if self._window:
            try:
                js = f"window.onPlayerUpdate && window.onPlayerUpdate({json.dumps(payload)})"
                self._window.evaluate_js(js)
            except Exception:
                pass

    def _emit_playlist_update(self, loaded_song: dict = None):
        if self._window:
            try:
                data = {
                    "playlist": self._playlist,
                    "current_index": self._playlist_index,
                    "repeat_mode": self._repeat_mode,
                    "shuffle": self._shuffle,
                    "loaded_song": loaded_song,
                }
                js = f"window.onPlaylistUpdate && window.onPlaylistUpdate({json.dumps(data)})"
                self._window.evaluate_js(js)
            except Exception:
                pass

    def _on_song_finished(self):
        def _auto_advance():
            time.sleep(1.1)
            if self._repeat_mode == "one":
                self._player.play()
                return
            if not self._playlist or self._playlist_index < 0:
                return

            if self._shuffle and len(self._playlist) > 1:
                choices = [i for i in range(len(self._playlist)) if i != self._playlist_index]
                next_idx = random.choice(choices)
            else:
                next_idx = self._playlist_index + 1
                if next_idx >= len(self._playlist):
                    if self._repeat_mode == "all":
                        next_idx = 0
                    else:
                        return

            res = self.play_playlist_index(next_idx, auto_start=True)
            if res.get("success"):
                self._emit_playlist_update(loaded_song=res)

        threading.Thread(target=_auto_advance, daemon=True).start()

    def get_init_data(self) -> dict:
        hwnd, game_title = find_game_window()
        return {
            "is_admin": is_admin(),
            "game_found": bool(hwnd),
            "game_title": game_title or "",
            "config": self._cfg,
            "samples": [
                {"id": s["id"], "title": s["title"], "bpm": s["bpm"], "format": s["format"], "sheet": s["sheet"].strip()}
                for s in SAMPLE_SONGS
            ],
            "note_labels": {str(m): midi_to_name(m) for m in range(48, 84)},
            "status": self._player.get_status(),
            "playlist": self._playlist,
            "playlist_index": self._playlist_index,
            "repeat_mode": self._repeat_mode,
            "shuffle": self._shuffle,
        }

    def check_game_status(self) -> dict:
        hwnd, game_title = find_game_window()
        return {
            "is_admin": is_admin(),
            "game_found": bool(hwnd),
            "game_title": game_title or "",
        }

    def set_always_on_top(self, enabled: bool) -> dict:
        self._cfg["on_top"] = bool(enabled)
        save_config(self._cfg)
        if self._window:
            set_window_rect_and_topmost(
                self._window.title,
                1020,
                700,
                bool(enabled),
            )
        return {"on_top": bool(enabled)}

    def set_mini_mode(self, mini: bool) -> dict:
        if self._window:
            if mini:
                set_window_rect_and_topmost(self._window.title, 490, 130, True)
            else:
                set_window_rect_and_topmost(
                    self._window.title,
                    1020,
                    700,
                    bool(self._cfg.get("on_top", False)),
                )
        return {"mini": bool(mini)}

    def open_midi_dialog(self) -> dict:
        if not self._window:
            return {"success": False, "error": "Cửa sổ chưa sẵn sàng"}
        dialog_type = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
        res = self._window.create_file_dialog(
            dialog_type,
            directory="",
            allow_multiple=False,
            file_types=("Tệp nhạc MIDI (*.mid;*.midi)", "Tất cả tệp (*.*)"),
        )
        if not res:
            return {"cancelled": True}
        path = res[0] if isinstance(res, (list, tuple)) else res
        out = self.load_midi(path)
        if out.get("success"):
            # Tự động lưu vào Danh Sách Phát để lần sau mở lại vẫn còn
            exists = any(it.get("title") == out["title"] and it.get("note_count") == out["note_count"] for it in self._playlist)
            if not exists:
                self.add_current_to_playlist()
                self._playlist_index = len(self._playlist) - 1
                self._emit_playlist_update()
        return out

    def load_midi(self, filepath: str, track_index=None) -> dict:
        try:
            data = load_midi_file(filepath, track_index=track_index)
            self._current_midi_path = filepath
            self._current_song_meta = {
                "title": data["title"],
                "source_type": "midi",
                "filepath": filepath,
                "duration": data["duration"],
                "note_count": len(data["notes"]),
            }
            self._player.set_song(data)
            return {
                "success": True,
                "title": data["title"],
                "duration": data["duration"],
                "note_count": len(data["notes"]),
                "tracks": data["tracks"],
                "suggested_transpose": data["suggested_transpose"],
                "filepath": filepath,
            }
        except Exception as e:
            return {"success": False, "error": f"Không đọc được file MIDI: {e}"}

    def select_midi_track(self, track_index) -> dict:
        if not self._current_midi_path:
            return {"success": False, "error": "Chưa có file MIDI"}
        idx = None if track_index in (None, "", "all") else int(track_index)
        return self.load_midi(self._current_midi_path, track_index=idx)

    def load_sheet_text(self, text: str, bpm: int = 120, title: str = "Sheet Nhạc", save_to_list: bool = True) -> dict:
        try:
            data = parse_text_sheet(text, bpm=int(bpm), title=title or "Sheet Nhạc")
            if not data["notes"]:
                return {"success": False, "error": "Không tìm thấy nốt nhạc hợp lệ trong sheet."}
            self._current_midi_path = None
            self._current_song_meta = {
                "title": data["title"],
                "source_type": "sheet",
                "sheet": text,
                "bpm": int(bpm),
                "duration": data["duration"],
                "note_count": len(data["notes"]),
            }
            self._player.set_song(data)
            if save_to_list:
                exists = any(
                    it.get("title") == data["title"] and it.get("note_count") == len(data["notes"])
                    for it in self._playlist
                )
                if not exists:
                    self.add_current_to_playlist()
                    self._playlist_index = len(self._playlist) - 1
                    self._emit_playlist_update()
            return {
                "success": True,
                "title": data["title"],
                "duration": data["duration"],
                "note_count": len(data["notes"]),
                "suggested_transpose": data["suggested_transpose"],
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def play(self) -> dict:
        ok = self._player.play()
        return {"success": ok, "status": self._player.get_status()}

    def pause(self) -> dict:
        self._player.pause()
        return {"status": self._player.get_status()}

    def stop(self) -> dict:
        self._player.stop()
        return {"status": self._player.get_status()}

    def seek(self, sec: float) -> dict:
        self._player.seek(sec)
        return {"status": self._player.get_status()}

    def set_playback_options(self, speed=None, transpose=None, auto_fold=None, auto_focus=None, hold_ms=None) -> dict:
        if speed is not None:
            self._player.speed = max(0.4, min(2.5, float(speed)))
        if transpose is not None:
            self._player.transpose = max(-24, min(24, int(transpose)))
        if auto_fold is not None:
            self._player.auto_fold = bool(auto_fold)
            self._cfg["auto_fold"] = bool(auto_fold)
        if auto_focus is not None:
            self._player.auto_focus_game = bool(auto_focus)
            self._cfg["auto_focus"] = bool(auto_focus)
        if hold_ms is not None:
            self._player.hold_ms = max(12.0, min(120.0, float(hold_ms)))
            self._cfg["hold_ms"] = float(hold_ms)
        save_config(self._cfg)
        return {"status": self._player.get_status()}

    def apply_preset_keymap(self, preset: str) -> dict:
        km = build_preset_keymap(preset)
        self._cfg["preset"] = preset
        self._cfg["keymap"] = km
        self._player.set_keymap(km)
        save_config(self._cfg)
        return {"success": True, "preset": preset, "keymap": km}

    def update_single_key(self, midi_str: str, combo: str) -> dict:
        combo = combo.strip().lower()
        # Kiểm tra phím hợp lệ trong SCAN_CODES
        parts = [p.strip() for p in combo.split("+") if p.strip()]
        if not parts or any(p not in SCAN_CODES for p in parts):
            return {"success": False, "error": f"Phím '{combo}' không hợp lệ."}
        self._cfg["preset"] = "custom"
        self._cfg["keymap"][str(midi_str)] = "+".join(parts)
        self._player.set_keymap(self._cfg["keymap"])
        save_config(self._cfg)
        return {"success": True, "preset": "custom", "keymap": self._cfg["keymap"]}

    def test_note_in_game(self, midi_str: str) -> dict:
        combo = self._cfg["keymap"].get(str(midi_str))
        if not combo:
            return {"success": False, "error": "Chưa gán phím cho nốt này"}
        if self._cfg.get("auto_focus", True):
            focus_game_window()
        ok = tap_key_combo(combo, hold_ms=40)
        return {"success": ok, "combo": combo}

    # --- Playlist APIs ---
    def add_midi_to_playlist_dialog(self) -> dict:
        if not self._window:
            return {"success": False, "error": "Cửa sổ chưa sẵn sàng"}
        dialog_type = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
        res = self._window.create_file_dialog(
            dialog_type,
            directory="",
            allow_multiple=True,
            file_types=("Tệp nhạc MIDI (*.mid;*.midi)", "Tất cả tệp (*.*)"),
        )
        if not res:
            return {"cancelled": True}

        paths = list(res) if isinstance(res, (list, tuple)) else [res]
        os.makedirs(SAVED_MIDIS_DIR, exist_ok=True)
        added = 0
        for p in paths:
            try:
                data = load_midi_file(p)
                item_id = str(uuid.uuid4())[:8]
                dest_path = os.path.join(SAVED_MIDIS_DIR, f"{item_id}_{os.path.basename(p)}")
                shutil.copy2(p, dest_path)
                self._playlist.append({
                    "id": item_id,
                    "title": data["title"],
                    "source_type": "midi",
                    "filepath": dest_path,
                    "duration": data["duration"],
                    "note_count": len(data["notes"]),
                })
                added += 1
            except Exception:
                pass
        if added > 0:
            if self._playlist_index < 0:
                self._playlist_index = 0
            save_playlist_file(self._playlist)
        return {
            "success": added > 0,
            "added": added,
            "playlist": self._playlist,
            "current_index": self._playlist_index,
        }

    def add_current_to_playlist(self) -> dict:
        if not self._current_song_meta:
            return {"success": False, "error": "Chưa có bài nhạc nào đang nạp"}
        item = dict(self._current_song_meta)
        item["id"] = str(uuid.uuid4())[:8]
        if item.get("source_type") == "midi" and item.get("filepath") and os.path.exists(item["filepath"]):
            os.makedirs(SAVED_MIDIS_DIR, exist_ok=True)
            dest = os.path.join(SAVED_MIDIS_DIR, f"{item['id']}_{os.path.basename(item['filepath'])}")
            if os.path.abspath(item["filepath"]) != os.path.abspath(dest):
                shutil.copy2(item["filepath"], dest)
                item["filepath"] = dest
        self._playlist.append(item)
        if self._playlist_index < 0:
            self._playlist_index = 0
        save_playlist_file(self._playlist)
        return {
            "success": True,
            "playlist": self._playlist,
            "current_index": self._playlist_index,
        }

    def play_playlist_index(self, index: int, auto_start: bool = True) -> dict:
        index = int(index)
        if not (0 <= index < len(self._playlist)):
            return {"success": False, "error": "Bài hát không tồn tại trong danh sách"}
        item = self._playlist[index]
        self._playlist_index = index
        if item["source_type"] == "midi":
            res = self.load_midi(item["filepath"])
        else:
            res = self.load_sheet_text(item["sheet"], bpm=item.get("bpm", 110), title=item["title"], save_to_list=False)
        if res.get("success") and auto_start:
            self._player.play()
        res["playlist_index"] = self._playlist_index
        return res

    def next_playlist_song(self) -> dict:
        if not self._playlist:
            return {"success": False, "error": "Playlist đang trống"}
        if self._shuffle and len(self._playlist) > 1:
            choices = [i for i in range(len(self._playlist)) if i != self._playlist_index]
            nxt = random.choice(choices)
        else:
            nxt = (self._playlist_index + 1) % len(self._playlist)
        return self.play_playlist_index(nxt, auto_start=True)

    def prev_playlist_song(self) -> dict:
        if not self._playlist:
            return {"success": False, "error": "Playlist đang trống"}
        prv = (self._playlist_index - 1) % len(self._playlist)
        return self.play_playlist_index(prv, auto_start=True)

    def remove_playlist_item(self, index: int) -> dict:
        index = int(index)
        if 0 <= index < len(self._playlist):
            removed = self._playlist.pop(index)
            if removed.get("source_type") == "midi" and removed.get("filepath"):
                fp = removed["filepath"]
                if os.path.abspath(fp).startswith(os.path.abspath(SAVED_MIDIS_DIR)) and os.path.exists(fp):
                    try:
                        os.remove(fp)
                    except Exception:
                        pass
            if not self._playlist:
                self._playlist_index = -1
            elif index < self._playlist_index:
                self._playlist_index -= 1
            elif index == self._playlist_index:
                self._playlist_index = min(self._playlist_index, len(self._playlist) - 1)
            save_playlist_file(self._playlist)
        return {"playlist": self._playlist, "current_index": self._playlist_index}

    def clear_playlist(self) -> dict:
        for item in self._playlist:
            if item.get("source_type") == "midi" and item.get("filepath"):
                fp = item["filepath"]
                if os.path.abspath(fp).startswith(os.path.abspath(SAVED_MIDIS_DIR)) and os.path.exists(fp):
                    try:
                        os.remove(fp)
                    except Exception:
                        pass
        self._playlist = []
        self._playlist_index = -1
        save_playlist_file(self._playlist)
        return {"playlist": [], "current_index": -1}

    def set_playlist_modes(self, repeat_mode=None, shuffle=None) -> dict:
        if repeat_mode in ("off", "all", "one"):
            self._repeat_mode = repeat_mode
        if shuffle is not None:
            self._shuffle = bool(shuffle)
        return {"repeat_mode": self._repeat_mode, "shuffle": self._shuffle}

    def check_for_updates(self) -> dict:
        url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "NSH-AutoPiano"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            tag = str(data.get("tag_name", "")).lstrip("vV").strip()
            html_url = data.get("html_url", f"https://github.com/{GITHUB_REPO}/releases")
            dl_url = html_url
            for asset in data.get("assets", []):
                if str(asset.get("name", "")).lower().endswith(".exe"):
                    dl_url = asset.get("browser_download_url", html_url)
                    break
            has_update = bool(tag and tuple(int(x) for x in tag.split(".") if x.isdigit()) > tuple(int(x) for x in APP_VERSION.split(".") if x.isdigit()))
            return {
                "success": True,
                "current_version": APP_VERSION,
                "latest_version": tag or APP_VERSION,
                "has_update": has_update,
                "download_url": dl_url,
            }
        except Exception as e:
            return {"success": False, "error": str(e), "current_version": APP_VERSION}

    def open_url(self, url: str):
        if url:
            webbrowser.open(url)


def main():
    res_dir = get_resource_dir()
    index_path = os.path.join(res_dir, "ui", "index.html")
    api = AutoPianoApi()
    window = webview.create_window(
        title="Nghịch Thủy Hàn • Cổ Cầm Auto Studio | TBOYSTUDIO - Nguyễn Đức Thuận",
        url=index_path,
        js_api=api,
        width=1020,
        height=700,
        min_size=(420, 115),
        background_color="#F5F6F8",
        on_top=bool(api._cfg.get("on_top", False)),
    )
    api.set_window(window)
    webview.start(debug=False)


if __name__ == "__main__":
    main()
