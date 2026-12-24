const startedAt = performance.now();
let lastFrame = startedAt;
let frames = 0;
let fps = 0;

function frame(now) {
  frames += 1;
  if (now - lastFrame >= 1000) {
    fps = frames * 1000 / (now - lastFrame);
    frames = 0;
    lastFrame = now;
    window.__lyricsLabFps = fps;
  }
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);

window.setTrackState = function (state) {
  document.getElementById("title").textContent = state.title;
  document.getElementById("artist").textContent = state.artist + " · " + state.album;
  const seconds = Math.floor(state.position);
  document.getElementById("elapsed").textContent =
    Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  document.getElementById("progress").style.width =
    Math.max(0, Math.min(100, state.position / state.duration * 100)) + "%";
};
