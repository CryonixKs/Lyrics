/*
 * Lyrics UI bridge contract.
 *
 * This file is intentionally independent from QtWebChannel so the preview
 * remains usable in an ordinary browser. The desktop host can call
 * window.LyricsUI methods after the page loads and subscribe to
 * lyrics-ui-action events to receive user interactions.
 */
(() => {
  "use strict";

  const byId = id => document.getElementById(id);
  const emit = (action, detail = {}) => {
    window.dispatchEvent(new CustomEvent("lyrics-ui-action", {
      detail: { action, ...detail }
    }));
  };

  function safeText(element, value, fallback = "") {
    if (element) element.textContent = value == null ? fallback : String(value);
  }

  function renderLyrics(lines, activeIndex = 0) {
    const host = byId("lyricsLines");
    if (!host) return;
    const normalized = Array.isArray(lines) ? lines : [];
    host.replaceChildren();
    if (!normalized.length) {
      const empty = document.createElement("p");
      empty.className = "lyric-line lyric-current";
      empty.textContent = "Esperando letras…";
      host.append(empty);
      safeText(byId("miniLyric"), "Esperando letras…");
      return;
    }

    const index = Math.max(0, Math.min(normalized.length - 1, Number(activeIndex) || 0));
    normalized.slice(Math.max(0, index - 2), Math.min(normalized.length, index + 4))
      .forEach((item, offset) => {
        const absoluteIndex = Math.max(0, index - 2) + offset;
        const text = typeof item === "string" ? item : item.text;
        const line = document.createElement("p");
        line.className = "lyric-line " +
          (absoluteIndex < index ? "lyric-past" : absoluteIndex === index
            ? "lyric-current" : "lyric-next");
        if (absoluteIndex > index + 1) line.classList.add("lyric-distant");
        line.textContent = text == null ? "" : String(text);
        host.append(line);
      });
    safeText(byId("miniLyric"),
      typeof normalized[index] === "string" ? normalized[index] : normalized[index].text);
  }

  window.LyricsUI = Object.freeze({
    updateTrack(track = {}) {
      safeText(byId("songTitle"), track.title, "Sin reproducción");
      safeText(byId("artistName"), track.artist, "Abre Spotify y reproduce algo");
      safeText(byId("miniSongTitle"), track.title, "Sin reproducción");
      safeText(byId("miniArtistName"), track.artist, "");
      safeText(byId("duration"), this.formatTime(track.duration));
      const art = document.querySelector(".album-art");
      if (art && typeof track.artworkUrl === "string" && track.artworkUrl) {
        let image = art.querySelector("img.cover-art-photo");
        if (!image) {
          image = document.createElement("img");
          image.className = "cover-art-photo";
          image.alt = "Portada del álbum";
          image.style.cssText = "position:absolute;inset:0;width:100%;height:100%;object-fit:cover;border-radius:inherit";
          art.style.position = "relative";
          art.append(image);
        }
        image.src = track.artworkUrl;
        art.querySelectorAll(".album-word,.album-caption").forEach(node => { node.hidden = true; });
      }
      if (Array.isArray(track.lyrics)) renderLyrics(track.lyrics, track.activeIndex || 0);
      this.updatePlayback({ playing: Boolean(track.playing) });
    },

    updateLyrics(lines, activeIndex = 0) {
      renderLyrics(lines, activeIndex);
    },

    updatePlayback({ playing } = {}) {
      const active = Boolean(playing);
      [byId("playBtn"), byId("miniPlayBtn")].forEach(button => {
        if (!button) return;
        button.classList.toggle("is-playing", active);
        button.setAttribute("aria-label", active ? "Pausar" : "Reproducir");
        button.title = active ? "Pausar" : "Reproducir";
      });
    },

    updateProgress({ position = 0, duration = 0 } = {}) {
      const max = Math.max(0, Number(duration) || 0);
      const value = Math.max(0, Math.min(max || Number(position), Number(position) || 0));
      const slider = byId("progress");
      if (slider) {
        slider.max = String(max || 1);
        slider.value = String(value);
      }
      safeText(byId("currentTime"), this.formatTime(value));
      safeText(byId("duration"), this.formatTime(max));
      const percentage = max > 0 ? value / max * 100 : 0;
      const fill = byId("miniProgressFill");
      if (fill) fill.style.width = percentage + "%";
    },

    updateAudioLevels(levels) {
      window.dispatchEvent(new CustomEvent("lyrics-ui-audio-levels", {
        detail: { levels: Array.isArray(levels) ? levels.slice(0, 64) : [] }
      }));
    },

    setMiniMode(enabled) {
      const root = byId("lyricsWindow");
      if (root) root.classList.toggle("mini-mode", Boolean(enabled));
    },

    setPinned(enabled) {
      byId("pinBtn")?.classList.toggle("is-active", Boolean(enabled));
    },

    setBlurred(enabled) {
      const root = byId("lyricsWindow");
      root?.classList.toggle("is-blurred", Boolean(enabled));
      root?.classList.toggle("is-lyric-blurred", Boolean(enabled));
      byId("blurBtn")?.classList.toggle("is-active", Boolean(enabled));
    },

    setTransparent(enabled) {
      byId("lyricsWindow")?.classList.toggle("is-transparent", Boolean(enabled));
      byId("transparencyBtn")?.classList.toggle("is-active", Boolean(enabled));
    },

    formatTime(value) {
      const seconds = Math.max(0, Math.floor(Number(value) || 0));
      return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
    }
  });

  // La barra superior conserva el movimiento de la ventana frameless de Qt.
  document.querySelector(".window-bar")?.addEventListener("pointerdown", event => {
    if (event.button !== 0 || event.target.closest("button")) return;
    window.lyricsHost?.beginMove();
  });

  // En escritorio, Qt WebChannel envía las acciones al controlador Python.
  if (typeof QWebChannel !== "undefined" && window.qt?.webChannelTransport) {
    new QWebChannel(window.qt.webChannelTransport, channel => {
      window.lyricsHost = channel.objects.lyricsHost;
      window.addEventListener("lyrics-ui-action", event => {
        const detail = event.detail || {};
        window.lyricsHost?.sendAction(detail.action || "", Number(detail.position) || 0);
      });
    });
  }

  const actions = [
    ["playBtn", "play"], ["miniPlayBtn", "play"],
    ["previousBtn", "previous"], ["miniPreviousBtn", "previous"],
    ["nextBtn", "next"], ["miniNextBtn", "next"],
    ["pinBtn", "pin"], ["miniBtn", "mini"],
    ["blurBtn", "blur"], ["transparencyBtn", "transparency"],
    ["expandBtn", "expand"], ["settingsBtn", "settings"],
    ["settingsCloseBtn", "settings-close"]
  ];
  actions.forEach(([id, action]) => {
    byId(id)?.addEventListener("click", () => emit(action));
  });

  byId("progress")?.addEventListener("change", event => {
    emit("seek", { position: Number(event.currentTarget.value) || 0 });
  });
})();
