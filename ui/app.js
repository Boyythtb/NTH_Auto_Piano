const SHARP_PCS = new Set([1, 3, 6, 8, 10]);
const OCTAVE_ROWS = [
  { label: "Cao", startMidi: 72 },
  { label: "Vừa", startMidi: 60 },
  { label: "Thấp", startMidi: 48 },
];

let appState = {
  keymap: {},
  noteLabels: {},
  samples: [],
  onTop: false,
  editingMidi: null,
  suggestedTranspose: 0,
  playlist: [],
  playlistIndex: -1,
  repeatMode: "all",
  shuffle: false,
};

function fmtTime(sec) {
  const s = Math.max(0, Math.floor(sec || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${r.toString().padStart(2, "0")}`;
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => el.classList.add("hidden"), 2600);
}

function formatKeyShort(combo) {
  if (!combo) return "-";
  return combo
    .replace("shift+", "S+")
    .replace("ctrl+", "C+")
    .replace("alt+", "A+")
    .toUpperCase();
}

function renderKeyboard(containerId, isEditor = false) {
  const container = document.getElementById(containerId);
  container.innerHTML = "";

  for (const row of OCTAVE_ROWS) {
    const rowEl = document.createElement("div");
    rowEl.className = "octave-row";

    const lbl = document.createElement("div");
    lbl.className = "oct-label";
    lbl.textContent = row.label;
    rowEl.appendChild(lbl);

    for (let i = 0; i < 12; i++) {
      const midi = row.startMidi + i;
      const isSharp = SHARP_PCS.has(midi % 12);
      const cell = document.createElement("div");
      cell.className = `key-cell ${isSharp ? "sharp" : "natural"}`;
      cell.dataset.midi = String(midi);

      const dot = document.createElement("div");
      dot.className = "key-dot";

      const bind = document.createElement("div");
      bind.className = "key-bind";
      bind.textContent = formatKeyShort(appState.keymap[String(midi)]);

      const note = document.createElement("div");
      note.className = "key-note";
      note.textContent = appState.noteLabels[String(midi)] || midi;

      cell.appendChild(dot);
      cell.appendChild(bind);
      cell.appendChild(note);

      cell.addEventListener("click", () => {
        if (isEditor) {
          openKeyModal(String(midi));
        } else {
          testSingleNote(String(midi));
        }
      });

      rowEl.appendChild(cell);
    }

    container.appendChild(rowEl);
  }
}

function renderAllKeyboards() {
  renderKeyboard("liveKeyboard", false);
  renderKeyboard("keymapEditor", true);
}

function updateGameBadges(info) {
  const gameBadge = document.getElementById("gameStatusBadge");
  const adminBadge = document.getElementById("adminBadge");

  if (info.game_found) {
    gameBadge.innerHTML = `<i class="status-dot"></i> Đã kết nối: ${info.game_title}`;
    gameBadge.className = "pill pill-ok";
  } else {
    gameBadge.innerHTML = `<i class="status-dot"></i> Chưa thấy cửa sổ Nghịch Thủy Hàn`;
    gameBadge.className = "pill pill-warn";
  }

  if (info.is_admin) {
    adminBadge.textContent = "Admin";
    adminBadge.className = "pill pill-ok";
  } else {
    adminBadge.textContent = "User";
    adminBadge.title = "Nếu game không nhận phím hãy chạy app bằng quyền Administrator";
    adminBadge.className = "pill pill-muted";
  }
}

function renderSamples(samples) {
  const box = document.getElementById("sampleList");
  box.innerHTML = "";
  for (const s of samples) {
    const item = document.createElement("div");
    item.className = "sample-item";
    item.innerHTML = `<h4>${s.title}</h4><div class="meta-text">${s.format} • ${s.bpm} BPM</div>`;
    item.addEventListener("click", async () => {
      document.getElementById("sheetTitleInput").value = s.title;
      document.getElementById("sheetBpm").value = s.bpm;
      document.getElementById("sheetTextarea").value = s.sheet;
      const res = await window.pywebview.api.load_sheet_text(s.sheet, s.bpm, s.title);
      if (res.success) {
        onSongLoaded(res, true);
        document.querySelector('.tab-btn[data-tab="player"]').click();
        showToast(`Đã nạp: ${s.title}`);
      } else {
        showToast(res.error || "Lỗi nạp bài mẫu");
      }
    });
    box.appendChild(item);
  }
}

function onSongLoaded(res, isSheet = false) {
  document.getElementById("songTitle").textContent = res.title || "Bài nhạc";
  document.getElementById("miniSongTitle").textContent = res.title || "Bài nhạc";
  document.getElementById("songMeta").textContent = `${res.note_count} nốt • Thời lượng ${fmtTime(res.duration)} • Gợi ý Transpose: ${res.suggested_transpose >= 0 ? "+" : ""}${res.suggested_transpose}`;
  document.getElementById("seekBar").max = res.duration || 100;
  document.getElementById("seekBar").value = 0;
  document.getElementById("timeCurrent").textContent = "0:00";
  document.getElementById("timeTotal").textContent = fmtTime(res.duration);
  document.getElementById("miniTimeText").textContent = `0:00 / ${fmtTime(res.duration)}`;
  document.getElementById("miniProgressFill").style.width = "0%";
  appState.suggestedTranspose = res.suggested_transpose || 0;

  // Tự động áp dụng Auto Tông C để khớp 21/36 phím mượt nhất
  const trRange = document.getElementById("transposeRange");
  if (trRange) {
    trRange.value = String(appState.suggestedTranspose);
    document.getElementById("transposeVal").textContent =
      appState.suggestedTranspose >= 0 ? `+${appState.suggestedTranspose}` : String(appState.suggestedTranspose);
    window.pywebview.api.set_playback_options(null, appState.suggestedTranspose, null, null, null);
  }

  const trackRow = document.getElementById("trackRow");
  const trackSel = document.getElementById("trackSelect");
  if (!isSheet && res.tracks && res.tracks.length > 1) {
    trackSel.innerHTML = `<option value="all">Tất cả các Track (${res.note_count} nốt)</option>`;
    for (const t of res.tracks) {
      const opt = document.createElement("option");
      opt.value = String(t.index);
      opt.textContent = `${t.name} (${t.notes} nốt)`;
      trackSel.appendChild(opt);
    }
    trackRow.classList.remove("hidden");
  } else {
    trackRow.classList.add("hidden");
  }
}

window.onPlayerUpdate = function (payload) {
  const btn = document.getElementById("btnPlayPause");
  const miniPlayBtn = document.getElementById("btnMiniPlay");
  const disc = document.getElementById("discArt");
  const eq = document.getElementById("eqBars");

  if (payload.state === "playing") {
    btn.textContent = "⏸ Tạm dừng (F9)";
    miniPlayBtn.textContent = "⏸";
    disc.classList.add("spinning");
    eq.classList.add("active");
  } else if (payload.state === "paused") {
    btn.textContent = "▶ Tiếp tục (F9)";
    miniPlayBtn.textContent = "▶";
    disc.classList.remove("spinning");
    eq.classList.remove("active");
  } else {
    btn.textContent = "▶ Bắt đầu (F9)";
    miniPlayBtn.textContent = "▶";
    disc.classList.remove("spinning");
    eq.classList.remove("active");
  }

  const pos = payload.position || 0;
  const dur = payload.duration || 0;
  document.getElementById("seekBar").value = pos;
  document.getElementById("timeCurrent").textContent = fmtTime(pos);
  document.getElementById("timeTotal").textContent = fmtTime(dur);
  document.getElementById("miniTimeText").textContent = `${fmtTime(pos)} / ${fmtTime(dur)}`;
  const pct = dur > 0 ? Math.min(100, (pos / dur) * 100) : 0;
  document.getElementById("miniProgressFill").style.width = `${pct.toFixed(1)}%`;

  if (payload.active_midis && payload.active_midis.length > 0) {
    for (const m of payload.active_midis) {
      const cell = document.querySelector(`#liveKeyboard .key-cell[data-midi="${m}"]`);
      if (cell) {
        cell.classList.add("active-hit");
        setTimeout(() => cell.classList.remove("active-hit"), 180);
      }
    }
  }
};

function renderPlaylist() {
  const box = document.getElementById("playlistBox");
  if (!appState.playlist || appState.playlist.length === 0) {
    box.innerHTML = `<div class="empty-state">Danh sách phát đang trống. Bấm <b>+ Thêm MIDI</b> hoặc <b>+ Bài hiện tại</b>.</div>`;
    return;
  }
  box.innerHTML = "";
  appState.playlist.forEach((item, idx) => {
    const row = document.createElement("div");
    row.className = `playlist-item ${idx === appState.playlistIndex ? "active-song" : ""}`;

    const info = document.createElement("div");
    info.className = "playlist-info";
    info.innerHTML = `
      <div class="playlist-title">${idx + 1}. ${item.title}</div>
      <div class="meta-text">${item.source_type === "midi" ? "MIDI" : "Sheet"} • ${item.note_count || 0} nốt • ${fmtTime(item.duration || 0)}</div>
    `;

    const rmBtn = document.createElement("button");
    rmBtn.className = "playlist-remove";
    rmBtn.textContent = "✕";
    rmBtn.title = "Xóa khỏi danh sách";
    rmBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const res = await window.pywebview.api.remove_playlist_item(idx);
      appState.playlist = res.playlist;
      appState.playlistIndex = res.current_index;
      renderPlaylist();
    });

    row.appendChild(info);
    row.appendChild(rmBtn);
    row.addEventListener("click", async () => {
      const res = await window.pywebview.api.play_playlist_index(idx, true);
      if (res.success) {
        appState.playlistIndex = res.playlist_index;
        onSongLoaded(res, item.source_type !== "midi");
        renderPlaylist();
      } else {
        showToast(res.error || "Không phát được bài này");
      }
    });
    box.appendChild(row);
  });
}

function updatePlaylistModeButtons() {
  const repBtn = document.getElementById("btnRepeatMode");
  const shufBtn = document.getElementById("btnShuffleMode");
  const labels = {
    all: "🔁",
    one: "🔂",
    off: "🔁",
  };
  repBtn.textContent = labels[appState.repeatMode] || "🔁";
  repBtn.title = appState.repeatMode === "all" ? "Lặp: Tất cả" : (appState.repeatMode === "one" ? "Lặp: 1 bài" : "Lặp: Tắt");
  repBtn.classList.toggle("active-pin", appState.repeatMode !== "off");

  shufBtn.textContent = "🔀";
  shufBtn.title = appState.shuffle ? "Trộn: Bật" : "Trộn: Tắt";
  shufBtn.classList.toggle("active-pin", appState.shuffle);
}

window.onPlaylistUpdate = function (data) {
  appState.playlist = data.playlist || [];
  appState.playlistIndex = data.current_index ?? -1;
  if (data.repeat_mode) appState.repeatMode = data.repeat_mode;
  if (typeof data.shuffle === "boolean") appState.shuffle = data.shuffle;
  if (data.loaded_song && data.loaded_song.success) {
    onSongLoaded(data.loaded_song, false);
  }
  renderPlaylist();
  updatePlaylistModeButtons();
};

async function testSingleNote(midiStr) {
  const cell = document.querySelector(`#liveKeyboard .key-cell[data-midi="${midiStr}"]`);
  if (cell) {
    cell.classList.add("active-hit");
    setTimeout(() => cell.classList.remove("active-hit"), 200);
  }
  const res = await window.pywebview.api.test_note_in_game(midiStr);
  if (!res.success) {
    showToast(res.error || "Không gửi được phím");
  }
}

function openKeyModal(midiStr) {
  appState.editingMidi = midiStr;
  const noteName = appState.noteLabels[midiStr] || midiStr;
  document.getElementById("modalNoteTitle").textContent = `Gán phím cho nốt ${noteName}`;
  const input = document.getElementById("modalKeyInput");
  input.value = appState.keymap[midiStr] || "";
  document.getElementById("keyModal").classList.remove("hidden");
  input.focus();
}

function setupModalEvents() {
  const modal = document.getElementById("keyModal");
  const input = document.getElementById("modalKeyInput");

  input.addEventListener("keydown", (e) => {
    if (["Enter", "Escape"].includes(e.key)) return;
    e.preventDefault();
    const parts = [];
    if (e.shiftKey && e.key !== "Shift") parts.push("shift");
    if (e.ctrlKey && e.key !== "Control") parts.push("ctrl");
    if (e.altKey && e.key !== "Alt") parts.push("alt");

    let main = e.key.toLowerCase();
    if (main === " ") main = "space";
    if (!["shift", "control", "alt"].includes(main)) {
      parts.push(main);
      input.value = parts.join("+");
    }
  });

  document.getElementById("btnModalCancel").addEventListener("click", () => {
    modal.classList.add("hidden");
  });

  document.getElementById("btnModalSave").addEventListener("click", async () => {
    const val = input.value.trim().toLowerCase();
    const res = await window.pywebview.api.update_single_key(appState.editingMidi, val);
    if (res.success) {
      appState.keymap = res.keymap;
      renderAllKeyboards();
      modal.classList.add("hidden");
      showToast(`Đã lưu phím: ${val}`);
    } else {
      showToast(res.error || "Phím không hợp lệ");
    }
  });
}

function setupEvents() {
  // Tabs
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    });
  });

  // Topbar
  document.getElementById("btnRefreshGame").addEventListener("click", async () => {
    const info = await window.pywebview.api.check_game_status();
    updateGameBadges(info);
    showToast(info.game_found ? "Đã kết nối cửa sổ Nghịch Thủy Hàn" : "Chưa thấy game đang mở");
  });

  document.getElementById("btnCheckUpdate").addEventListener("click", async () => {
    showToast("Đang kiểm tra bản cập nhật mới...");
    const res = await window.pywebview.api.check_for_updates();
    if (!res.success) {
      showToast("Chưa kiểm tra được (kiểm tra kết nối mạng).");
      return;
    }
    if (res.has_update) {
      showToast(`Có bản mới v${res.latest_version}! Đang mở link tải...`);
      await window.pywebview.api.open_url(res.download_url);
    } else {
      showToast(`Bạn đang dùng bản mới nhất (v${res.current_version}).`);
    }
  });

  document.getElementById("btnAlwaysOnTop").addEventListener("click", async () => {
    appState.onTop = !appState.onTop;
    await window.pywebview.api.set_always_on_top(appState.onTop);
    const btn = document.getElementById("btnAlwaysOnTop");
    btn.textContent = appState.onTop ? "📌 Ghim: Bật" : "📌 Ghim: Tắt";
    btn.classList.toggle("active-pin", appState.onTop);
  });

  // Mini Floating Bar toggle
  document.getElementById("btnMiniMode").addEventListener("click", async () => {
    document.getElementById("fullShell").classList.add("hidden");
    document.getElementById("miniBar").classList.remove("hidden");
    await window.pywebview.api.set_mini_mode(true);
  });
  document.getElementById("btnExpandMini").addEventListener("click", async () => {
    document.getElementById("miniBar").classList.add("hidden");
    document.getElementById("fullShell").classList.remove("hidden");
    await window.pywebview.api.set_mini_mode(false);
  });
  document.getElementById("btnMiniPlay").addEventListener("click", () => {
    document.getElementById("btnPlayPause").click();
  });
  document.getElementById("btnMiniPrev").addEventListener("click", () => {
    document.getElementById("btnPrevSong").click();
  });
  document.getElementById("btnMiniNext").addEventListener("click", () => {
    document.getElementById("btnNextSong").click();
  });
  document.getElementById("btnMiniStop").addEventListener("click", () => {
    document.getElementById("btnStop").click();
  });

  // MIDI open & track select
  document.getElementById("btnOpenMidi").addEventListener("click", async () => {
    const res = await window.pywebview.api.open_midi_dialog();
    if (res.cancelled) return;
    if (res.success) {
      onSongLoaded(res, false);
      showToast(`Đã nạp MIDI: ${res.title}`);
    } else {
      showToast(res.error || "Lỗi mở file MIDI");
    }
  });

  document.getElementById("trackSelect").addEventListener("change", async (e) => {
    const res = await window.pywebview.api.select_midi_track(e.target.value);
    if (res.success) {
      onSongLoaded(res, false);
      showToast("Đã chuyển Track MIDI");
    }
  });

  // Transport
  document.getElementById("btnPlayPause").addEventListener("click", async () => {
    const curText = document.getElementById("btnPlayPause").textContent;
    if (curText.includes("Tạm dừng")) {
      await window.pywebview.api.pause();
    } else {
      const r = await window.pywebview.api.play();
      if (!r.success) showToast("Vui lòng nạp bài nhạc hoặc chọn bài mẫu trước!");
    }
  });

  document.getElementById("btnStop").addEventListener("click", () => {
    window.pywebview.api.stop();
  });

  document.getElementById("btnPrevSong").addEventListener("click", async () => {
    const res = await window.pywebview.api.prev_playlist_song();
    if (res.success) {
      appState.playlistIndex = res.playlist_index;
      onSongLoaded(res, false);
      renderPlaylist();
    } else {
      showToast(res.error || "Playlist đang trống");
    }
  });

  document.getElementById("btnNextSong").addEventListener("click", async () => {
    const res = await window.pywebview.api.next_playlist_song();
    if (res.success) {
      appState.playlistIndex = res.playlist_index;
      onSongLoaded(res, false);
      renderPlaylist();
    } else {
      showToast(res.error || "Playlist đang trống");
    }
  });

  // Playlist buttons
  document.getElementById("btnAddMidiPlaylist").addEventListener("click", async () => {
    const res = await window.pywebview.api.add_midi_to_playlist_dialog();
    if (res.cancelled) return;
    if (res.success) {
      appState.playlist = res.playlist;
      appState.playlistIndex = res.current_index;
      renderPlaylist();
      showToast(`Đã thêm ${res.added} bài vào Playlist`);
    } else {
      showToast(res.error || "Không thêm được file MIDI");
    }
  });

  document.getElementById("btnAddCurrentPlaylist").addEventListener("click", async () => {
    const res = await window.pywebview.api.add_current_to_playlist();
    if (res.success) {
      appState.playlist = res.playlist;
      appState.playlistIndex = res.current_index;
      renderPlaylist();
      showToast("Đã thêm bài hiện tại vào Playlist");
    } else {
      showToast(res.error || "Chưa có bài nhạc đang mở");
    }
  });

  document.getElementById("btnRepeatMode").addEventListener("click", async () => {
    const order = ["all", "one", "off"];
    const nxt = order[(order.indexOf(appState.repeatMode) + 1) % order.length];
    const res = await window.pywebview.api.set_playlist_modes(nxt, null);
    appState.repeatMode = res.repeat_mode;
    updatePlaylistModeButtons();
  });

  document.getElementById("btnShuffleMode").addEventListener("click", async () => {
    const res = await window.pywebview.api.set_playlist_modes(null, !appState.shuffle);
    appState.shuffle = res.shuffle;
    updatePlaylistModeButtons();
  });

  document.getElementById("btnClearPlaylist").addEventListener("click", async () => {
    const res = await window.pywebview.api.clear_playlist();
    appState.playlist = res.playlist;
    appState.playlistIndex = res.current_index;
    renderPlaylist();
    showToast("Đã xóa toàn bộ Playlist");
  });

  document.getElementById("seekBar").addEventListener("change", (e) => {
    window.pywebview.api.seek(parseFloat(e.target.value));
  });

  // Speed & Transpose
  const speedRange = document.getElementById("speedRange");
  speedRange.addEventListener("input", () => {
    const v = parseFloat(speedRange.value);
    document.getElementById("speedVal").textContent = `${v.toFixed(2)}x`;
    window.pywebview.api.set_playback_options(v, null, null, null, null);
  });

  const trRange = document.getElementById("transposeRange");
  trRange.addEventListener("input", () => {
    const v = parseInt(trRange.value, 10);
    document.getElementById("transposeVal").textContent = v >= 0 ? `+${v}` : String(v);
    window.pywebview.api.set_playback_options(null, v, null, null, null);
  });

  document.getElementById("btnAutoTranspose").addEventListener("click", () => {
    const v = appState.suggestedTranspose || 0;
    trRange.value = String(v);
    document.getElementById("transposeVal").textContent = v >= 0 ? `+${v}` : String(v);
    window.pywebview.api.set_playback_options(null, v, null, null, null);
    showToast(`Đã chỉnh Transpose về ${v >= 0 ? "+" : ""}${v}`);
  });

  document.getElementById("chkAutoFocus").addEventListener("change", (e) => {
    window.pywebview.api.set_playback_options(null, null, null, e.target.checked, null);
  });

  document.getElementById("chkAutoFold").addEventListener("change", (e) => {
    window.pywebview.api.set_playback_options(null, null, e.target.checked, null, null);
  });

  // Sheet Tab
  async function handleSheetLoad(autoPlay) {
    const text = document.getElementById("sheetTextarea").value;
    const bpm = parseInt(document.getElementById("sheetBpm").value || "110", 10);
    const title = document.getElementById("sheetTitleInput").value || "Sheet Tự Nhập";
    const res = await window.pywebview.api.load_sheet_text(text, bpm, title);
    if (res.success) {
      onSongLoaded(res, true);
      document.querySelector('.tab-btn[data-tab="player"]').click();
      showToast(`Đã nạp Sheet (${res.note_count} nốt)`);
      if (autoPlay) {
        await window.pywebview.api.play();
      }
    } else {
      showToast(res.error || "Sheet không hợp lệ");
    }
  }

  document.getElementById("btnLoadSheet").addEventListener("click", () => handleSheetLoad(false));
  document.getElementById("btnLoadAndPlaySheet").addEventListener("click", () => handleSheetLoad(true));

  // Presets
  document.querySelectorAll(".preset-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const res = await window.pywebview.api.apply_preset_keymap(btn.dataset.preset);
      if (res.success) {
        appState.keymap = res.keymap;
        renderAllKeyboards();
        showToast(`Đã áp dụng cấu hình: ${btn.textContent}`);
      }
    });
  });

  setupModalEvents();
}

window.addEventListener("pywebviewready", async () => {
  const data = await window.pywebview.api.get_init_data();
  appState.keymap = data.config.keymap;
  appState.noteLabels = data.note_labels;
  appState.samples = data.samples;
  appState.onTop = Boolean(data.config.on_top);
  appState.playlist = data.playlist || [];
  appState.playlistIndex = data.playlist_index ?? -1;
  appState.repeatMode = data.repeat_mode || "all";
  appState.shuffle = Boolean(data.shuffle);

  document.getElementById("chkAutoFocus").checked = Boolean(data.config.auto_focus);
  document.getElementById("chkAutoFold").checked = Boolean(data.config.auto_fold);

  const pinBtn = document.getElementById("btnAlwaysOnTop");
  pinBtn.textContent = appState.onTop ? "📌 Ghim: Bật" : "📌 Ghim: Tắt";
  pinBtn.classList.toggle("active-pin", appState.onTop);

  updateGameBadges(data);
  renderAllKeyboards();
  renderSamples(data.samples);
  renderPlaylist();
  updatePlaylistModeButtons();
  setupEvents();
});
