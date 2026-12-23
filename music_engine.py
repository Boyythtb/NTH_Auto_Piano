import json
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import mido

from win_input import (
    SCAN_CODES,
    focus_game_window,
    release_all_modifiers,
    tap_chord,
)

# 36 nốt từ C3 (48) đến B5 (83)
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
NATURAL_PCS = {0, 2, 4, 5, 7, 9, 11}  # C, D, E, F, G, A, B

# 21 phím tự nhiên mặc định trong Nghịch Thủy Hàn
NATURAL_KEY_BY_MIDI = {
    # Thấp (C3 - B3)
    48: "z", 50: "x", 52: "c", 53: "v", 55: "b", 57: "n", 59: "m",
    # Vừa (C4 - B4)
    60: "a", 62: "s", 64: "d", 65: "f", 67: "g", 69: "h", 71: "j",
    # Cao (C5 - B5)
    72: "q", 74: "w", 76: "e", 77: "r", 79: "t", 81: "y", 83: "u",
}

# Ánh xạ nốt thăng -> nốt tự nhiên bên dưới (dùng cho Shift+phím hoặc Ctrl+phím)
SHARP_BASE_MIDI = {
    49: 48, 51: 50, 54: 53, 56: 55, 58: 57,
    61: 60, 63: 62, 66: 65, 68: 67, 70: 69,
    73: 72, 75: 74, 78: 77, 80: 79, 82: 81,
}


def midi_to_name(midi: int) -> str:
    pc = midi % 12
    octave = (midi // 12) - 1
    return f"{NOTE_NAMES[pc]}{octave}"


def build_preset_keymap(mode: str = "shift") -> dict[str, str]:
    """Tạo bảng ánh xạ 36 phím theo preset: 'shift', 'ctrl', '21key'."""
    keymap: dict[str, str] = {}
    for midi in range(48, 84):
        if midi in NATURAL_KEY_BY_MIDI:
            keymap[str(midi)] = NATURAL_KEY_BY_MIDI[midi]
        else:
            base_midi = SHARP_BASE_MIDI[midi]
            base_key = NATURAL_KEY_BY_MIDI[base_midi]
            if mode == "ctrl":
                keymap[str(midi)] = f"ctrl+{base_key}"
            elif mode == "21key":
                keymap[str(midi)] = base_key
            else:  # 'shift' mặc định
                keymap[str(midi)] = f"shift+{base_key}"
    return keymap


def fold_midi_to_range(midi: int, low: int = 48, high: int = 83) -> int:
    """Gấp quãng tám để nốt nằm trong tầm 36 phím (C3 - B5)."""
    while midi < low:
        midi += 12
    while midi > high:
        midi -= 12
    return midi


@dataclass
class NoteEvent:
    time_sec: float
    midi: int
    duration_sec: float = 0.15


def load_midi_file(filepath: str, track_index: Optional[int] = None) -> dict:
    """Đọc file MIDI và trích xuất danh sách nốt theo thời gian thực (giây)."""
    mid = mido.MidiFile(filepath)
    ticks_per_beat = mid.ticks_per_beat or 480

    # Thu thập danh sách track có nốt
    tracks_info = []
    for idx, tr in enumerate(mid.tracks):
        note_count = sum(
            1 for msg in tr
            if msg.type == "note_on" and msg.velocity > 0 and getattr(msg, "channel", 0) != 9
        )
        name = tr.name.strip() if getattr(tr, "name", "") else f"Track {idx + 1}"
        if note_count > 0:
            tracks_info.append({"index": idx, "name": name, "notes": note_count})

    # Nếu chỉ định 1 track cụ thể, giữ tempo events từ track 0 + nốt từ track được chọn
    if track_index is not None and 0 <= track_index < len(mid.tracks):
        tempo_track = mido.MidiTrack(
            [msg.copy() for msg in mid.tracks[0] if msg.is_meta and msg.type == "set_tempo"]
        )
        # Để tính tick chính xác khi tách track, tốt nhất duyệt trực tiếp trên mid.tracks[track_index]
        # kèm bản đồ tempo từ toàn bộ file
        tempo_changes = _extract_tempo_changes(mid)
        raw_notes = _extract_notes_from_track(mid.tracks[track_index], tempo_changes, ticks_per_beat)
    else:
        tempo_changes = _extract_tempo_changes(mid)
        raw_notes = []
        for tr in mid.tracks:
            raw_notes.extend(_extract_notes_from_track(tr, tempo_changes, ticks_per_beat))

    raw_notes.sort(key=lambda n: (n.time_sec, n.midi))

    # Chuẩn hóa thời gian bắt đầu về 0.2s để người dùng kịp phản ứng
    if raw_notes:
        first_t = raw_notes[0].time_sec
        offset = max(0.0, first_t - 0.15)
        if offset > 0:
            for n in raw_notes:
                n.time_sec = round(n.time_sec - offset, 4)

    duration = raw_notes[-1].time_sec + 0.5 if raw_notes else 0.0
    best_transpose = suggest_best_transpose([n.midi for n in raw_notes])

    return {
        "title": os.path.splitext(os.path.basename(filepath))[0],
        "source_type": "midi",
        "notes": raw_notes,
        "duration": round(duration, 2),
        "tracks": tracks_info,
        "suggested_transpose": best_transpose,
    }


def _extract_tempo_changes(mid: mido.MidiFile) -> list[tuple[int, int]]:
    """Trích xuất (abs_tick, tempo_us_per_beat) từ tất cả tracks."""
    changes = [(0, 500000)]  # mặc định 120 BPM
    for tr in mid.tracks:
        abs_tick = 0
        for msg in tr:
            abs_tick += msg.time
            if msg.type == "set_tempo":
                changes.append((abs_tick, msg.tempo))
    changes.sort(key=lambda x: x[0])
    # Loại bỏ trùng tick, giữ tempo sau cùng tại tick đó
    dedup: list[tuple[int, int]] = []
    for tick, tempo in changes:
        if dedup and dedup[-1][0] == tick:
            dedup[-1] = (tick, tempo)
        else:
            dedup.append((tick, tempo))
    return dedup


def _tick_to_sec(target_tick: int, tempo_changes: list[tuple[int, int]], ticks_per_beat: int) -> float:
    elapsed = 0.0
    prev_tick = 0
    prev_tempo = tempo_changes[0][1]
    for tick, tempo in tempo_changes[1:]:
        if target_tick <= tick:
            break
        elapsed += mido.tick2second(tick - prev_tick, ticks_per_beat, prev_tempo)
        prev_tick = tick
        prev_tempo = tempo
    elapsed += mido.tick2second(target_tick - prev_tick, ticks_per_beat, prev_tempo)
    return elapsed


def _extract_notes_from_track(
    track: mido.MidiTrack,
    tempo_changes: list[tuple[int, int]],
    ticks_per_beat: int,
) -> list[NoteEvent]:
    notes: list[NoteEvent] = []
    abs_tick = 0
    for msg in track:
        abs_tick += msg.time
        if msg.type == "note_on" and msg.velocity > 0 and getattr(msg, "channel", 0) != 9:
            t_sec = _tick_to_sec(abs_tick, tempo_changes, ticks_per_beat)
            notes.append(NoteEvent(time_sec=round(t_sec, 4), midi=msg.note))
    return notes


def suggest_best_transpose(midi_notes: list[int]) -> int:
    """Tìm độ dịch tông (-12..+12) giữ tối đa nốt trong tầm C3-B5 (tránh gập quãng) và khớp phím trắng."""
    if not midi_notes:
        return 0
    best_shift = 0
    best_score = -10**9
    for shift in range(-12, 13):
        score = 0
        for m in midi_notes:
            nm = m + shift
            if 48 <= nm <= 83:
                score += 6
            elif nm > 83:
                score -= 10
            else:
                score -= 3
            if (nm % 12) in NATURAL_PCS:
                score += 3
        if score > best_score or (score == best_score and abs(shift) < abs(best_shift)):
            best_score = score
            best_shift = shift
    return best_shift


# --- Sheet Chữ / Cổ Phổ Parser ---

KEY_TO_MIDI = {v: k for k, v in NATURAL_KEY_BY_MIDI.items()}
JIANPU_BASE = {"1": 60, "2": 62, "3": 64, "4": 65, "5": 67, "6": 69, "7": 71}
NOTE_NAME_RE = re.compile(r"^([A-Ga-g])([#b]?)(-?\d)$")
JIANPU_RE = re.compile(r"^([+\-]?)([1-7])([#b]?)(['.]*)$")
KEY_TOKEN_RE = re.compile(r"^([qwertuyasdfghjzxcvbnm])([#b]?)$", re.IGNORECASE)


def _parse_single_token(tok: str) -> Optional[int]:
    """Chuyển 1 token (Q, Q#, 1, 1', 1., 4#, C4, F#5) sang MIDI number."""
    tok = tok.strip()
    if not tok:
        return None

    # 1. Tên nốt chuẩn: C4, F#5, Bb3
    m = NOTE_NAME_RE.match(tok)
    if m:
        letter, acc, octv = m.groups()
        base_pc = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[letter.upper()]
        if acc == "#":
            base_pc += 1
        elif acc == "b":
            base_pc -= 1
        return (int(octv) + 1) * 12 + base_pc

    # 2. Phím game: Q, W, E, Q#, A, Z...
    m = KEY_TOKEN_RE.match(tok)
    if m:
        key_ch, acc = m.groups()
        midi = KEY_TO_MIDI.get(key_ch.lower())
        if midi is None:
            return None
        if acc == "#":
            midi += 1
        elif acc == "b":
            midi -= 1
        return midi

    # 3. Số Jianpu: 1..7, +1, -1, 1', 1., 1#
    m = JIANPU_RE.match(tok)
    if m:
        prefix, num, acc, suffix = m.groups()
        midi = JIANPU_BASE[num]
        if prefix == "+" or "'" in suffix:
            oct_shift = suffix.count("'") if "'" in suffix else 1
            midi += 12 * oct_shift
        elif prefix == "-" or "." in suffix:
            oct_shift = suffix.count(".") if "." in suffix else 1
            midi -= 12 * oct_shift
        if acc == "#":
            midi += 1
        elif acc == "b":
            midi -= 1
        return midi

    return None


def parse_text_sheet(text: str, bpm: int = 120, title: str = "Sheet Tùy Chỉnh") -> dict:
    """
    Parse sheet chữ/số thành danh sách NoteEvent.
    Hỗ trợ:
      - Q W E R T (phím game), Q# (thăng)
      - 1 2 3 4 5 6 7 (số Jianpu), 1' hoặc +1 (cao), 1. hoặc -1 (thấp)
      - C4 D4 E4 F#4 (tên nốt)
      - (Q E T) hoặc [1 3 5] (hợp âm)
      - - hoặc _ hoặc ~ (nghỉ 1 nhịp)
    """
    bpm = max(30, min(320, int(bpm)))
    step_sec = 60.0 / bpm

    # Lọc comment từng dòng (# hoặc // ở đầu hoặc sau khoảng trắng)
    clean_lines = []
    for line in text.splitlines():
        line = re.sub(r"//.*$", "", line)
        if line.strip().startswith("#"):
            continue
        clean_lines.append(line)
    clean_text = " ".join(clean_lines)

    # Tách các nhóm hợp âm (...) hoặc [...] hoặc token rời
    tokens = re.findall(r"\([^)]+\)|\[[^\]]+\]|[^\s,|/]+", clean_text)
    events: list[NoteEvent] = []
    cur_t = 0.2

    for raw_tok in tokens:
        tok = raw_tok.strip()
        if not tok:
            continue

        # Dấu nghỉ
        if tok in ("-", "_", "~", "0", "."):
            cur_t += step_sec
            continue

        # Hợp âm trong ngoặc () hoặc []
        if (tok.startswith("(") and tok.endswith(")")) or (tok.startswith("[") and tok.endswith("]")):
            inner = tok[1:-1].strip()
            sub_parts = re.split(r"[\s+]+", inner)
            chord_notes = []
            # Nếu viết dính liền như (QET) hoặc (135) không dấu cách
            if len(sub_parts) == 1 and len(sub_parts[0]) > 1 and _parse_single_token(sub_parts[0]) is None:
                sub_parts = list(sub_parts[0])
            for sp in sub_parts:
                m_val = _parse_single_token(sp)
                if m_val is not None:
                    chord_notes.append(m_val)
            if chord_notes:
                for m_val in chord_notes:
                    events.append(NoteEvent(time_sec=round(cur_t, 4), midi=m_val))
                cur_t += step_sec
            continue

        # Nốt nối dấu + không ngoặc: Q+E+T
        if "+" in tok and not tok.startswith("+"):
            sub_parts = tok.split("+")
            chord_notes = [_parse_single_token(sp) for sp in sub_parts]
            chord_notes = [m for m in chord_notes if m is not None]
            if chord_notes:
                for m_val in chord_notes:
                    events.append(NoteEvent(time_sec=round(cur_t, 4), midi=m_val))
                cur_t += step_sec
                continue

        # Token đơn hoặc cụm Genshin Dot-Notation (ví dụ: E....R..T..VA)
        if re.fullmatch(r"[qwertuyasdfghjzxcvbnm.]+", tok, re.IGNORECASE) and ("." in tok or (len(tok) > 1 and _parse_single_token(tok) is None)):
            dot_step = step_sec * 0.5
            for part in re.findall(r"[qwertuyasdfghjzxcvbnm]+|\.", tok, re.IGNORECASE):
                if part == ".":
                    cur_t += dot_step
                else:
                    chord_notes = [_parse_single_token(ch) for ch in part]
                    chord_notes = [m for m in chord_notes if m is not None]
                    for m_val in chord_notes:
                        events.append(NoteEvent(time_sec=round(cur_t, 4), midi=m_val))
                    cur_t += dot_step
            continue

        m_val = _parse_single_token(tok)
        if m_val is not None:
            events.append(NoteEvent(time_sec=round(cur_t, 4), midi=m_val))
            cur_t += step_sec

    duration = (events[-1].time_sec + step_sec) if events else 0.0
    return {
        "title": title,
        "source_type": "sheet",
        "notes": events,
        "duration": round(duration, 2),
        "tracks": [],
        "suggested_transpose": suggest_best_transpose([n.midi for n in events]),
    }


class MusicPlayer:
    """Bộ phát nhạc thời gian thực gửi phím trực tiếp vào Nghịch Thủy Hàn."""

    def __init__(
        self,
        on_progress: Optional[Callable[[dict], None]] = None,
        on_song_finished: Optional[Callable[[], None]] = None,
    ):
        self.on_progress = on_progress
        self.on_song_finished = on_song_finished
        self.notes: list[NoteEvent] = []
        self.duration: float = 0.0
        self.title: str = ""
        self.keymap: dict[str, str] = build_preset_keymap("shift")

        self.speed: float = 1.0
        self.transpose: int = 0
        self.auto_fold: bool = True
        self.auto_focus_game: bool = True
        self.hold_ms: float = 18.0
        self.max_polyphony: int = 2  # Mặc định tối đa 2 nốt (Giai điệu + 1 đệm) giúp Cổ Cầm sạch & không loạn

        self._state: str = "stopped"  # 'stopped', 'playing', 'paused'
        self._position_sec: float = 0.0
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._stop_flag = False
        self._pause_flag = False

    def set_song(self, song_data: dict):
        self.stop()
        with self._lock:
            self.notes = song_data.get("notes", [])
            self.duration = song_data.get("duration", 0.0)
            self.title = song_data.get("title", "")
            self._position_sec = 0.0
        self._emit_progress([])

    def set_keymap(self, keymap: dict[str, str]):
        with self._lock:
            self.keymap = dict(keymap)

    def get_status(self) -> dict:
        return {
            "state": self._state,
            "position": round(self._position_sec, 2),
            "duration": round(self.duration, 2),
            "title": self.title,
            "speed": self.speed,
            "transpose": self.transpose,
            "note_count": len(self.notes),
        }

    def play(self):
        if not self.notes:
            return False
        if self._state == "playing":
            return True

        if self.auto_focus_game:
            focus_game_window()

        if self._state == "paused":
            self._pause_flag = False
            self._state = "playing"
            self._emit_progress([])
            return True

        self._stop_flag = False
        self._pause_flag = False
        self._state = "playing"
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        return True

    def pause(self):
        if self._state == "playing":
            self._pause_flag = True
            self._state = "paused"
            release_all_modifiers()
            self._emit_progress([])

    def toggle_play_pause(self):
        if self._state == "playing":
            self.pause()
        else:
            self.play()

    def stop(self):
        self._stop_flag = True
        self._pause_flag = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.5)
        self._state = "stopped"
        self._position_sec = 0.0
        release_all_modifiers()
        self._emit_progress([])

    def seek(self, sec: float):
        sec = max(0.0, min(self.duration, float(sec)))
        with self._lock:
            self._position_sec = sec
        self._emit_progress([])

    def _resolve_combo(self, midi: int) -> tuple[int, Optional[str]]:
        shifted = midi + self.transpose
        if self.auto_fold:
            shifted = fold_midi_to_range(shifted)
        if not (48 <= shifted <= 83):
            return shifted, None
        combo = self.keymap.get(str(shifted))
        return shifted, combo

    def _run_loop(self):
        # Nhóm các nốt trong khoảng <= 12ms thành hợp âm
        groups: list[tuple[float, list[int]]] = []
        for n in self.notes:
            if groups and abs(n.time_sec - groups[-1][0]) <= 0.012:
                groups[-1][1].append(n.midi)
            else:
                groups.append((n.time_sec, [n.midi]))

        idx = 0
        while idx < len(groups) and groups[idx][0] < self._position_sec:
            idx += 1

        last_wall = time.perf_counter()
        last_ui_emit = 0.0

        while idx < len(groups) and not self._stop_flag:
            if self._pause_flag:
                time.sleep(0.03)
                last_wall = time.perf_counter()
                continue

            now_wall = time.perf_counter()
            dt = (now_wall - last_wall) * self.speed
            last_wall = now_wall
            self._position_sec += dt

            target_t, midi_list = groups[idx]
            if self._position_sec >= target_t:
                # Tự động điều chỉnh số nốt theo mật độ nhịp: đoạn chạy nhanh (<140ms) chỉ giữ 1 nốt giai điệu chính
                next_gap = (groups[idx + 1][0] - target_t) if idx + 1 < len(groups) else 1.0
                limit = 1 if next_gap < 0.14 else self.max_polyphony

                # Sắp xếp từ cao xuống thấp để luôn giữ nốt giai điệu chính
                sorted_midis = sorted(set(midi_list), reverse=True)
                combos = []
                active_midis = []
                for m in sorted_midis:
                    mapped_m, combo = self._resolve_combo(m)
                    if combo and combo not in combos:
                        combos.append(combo)
                        active_midis.append(mapped_m)
                        if len(combos) >= limit:
                            break

                if combos:
                    tap_chord(combos, hold_ms=self.hold_ms, strum_ms=0.0)

                self._emit_progress(active_midis)
                last_ui_emit = now_wall
                idx += 1
            else:
                if now_wall - last_ui_emit >= 0.12:
                    self._emit_progress([])
                    last_ui_emit = now_wall
                wait_sec = min(0.015, max(0.001, (target_t - self._position_sec) / max(0.2, self.speed) * 0.6))
                time.sleep(wait_sec)

        release_all_modifiers()
        if not self._stop_flag:
            self._state = "stopped"
            self._position_sec = 0.0
            self._emit_progress([])
            if self.on_song_finished:
                try:
                    self.on_song_finished()
                except Exception:
                    pass

    def _emit_progress(self, active_midis: list[int]):
        if self.on_progress:
            try:
                payload = self.get_status()
                payload["active_midis"] = active_midis
                self.on_progress(payload)
            except Exception:
                pass
