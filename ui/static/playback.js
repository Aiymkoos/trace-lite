"use strict";

// Переход завершается только после отрисовки кадра Plotly.
// При быстром перемещении по шкале последнее выбранное положение имеет приоритет.
class Playback {
  constructor(size, paint, changed, failure, clock = globalThis) {
    this.size = size;
    this.paint = paint;
    this.changed = changed;
    this.failure = failure;
    this.clock = clock;
    this.position = 0;
    this.drawn = 0;
    this.playing = false;
    this.busy = false;
    this.delay = 1650;
    this.timer = null;
  }
  cancel() {
    if (this.timer !== null) this.clock.clearTimeout(this.timer);
    this.timer = null;
  }
  pause() {
    this.cancel();
    this.playing = false;
    this.changed(this);
  }
  play() {
    if (this.size < 2 || this.playing) return;
    this.playing = true;
    if (this.position >= this.size - 1) this.position = 0;
    this.sync();
  }
  seek(index) {
    this.cancel();
    this.playing = false;
    this.position = Math.min(this.size - 1, Math.max(0, Math.round(index)));
    this.sync();
  }
  speed(rate) {
    if (rate > 0 && Number.isFinite(rate)) this.delay = 1650 / rate;
    if (this.playing) this.sync();
  }
  async sync() {
    this.cancel();
    if (this.busy) return;
    this.busy = true;
    try {
      while (this.drawn !== this.position) {
        const index = this.position;
        await this.paint(index);
        this.drawn = index;
      }
      this.changed(this);
      if (this.playing) {
        this.timer = this.clock.setTimeout(() => {
          this.timer = null;
          if (!this.playing) return;
          if (this.position + 1 >= this.size) return this.pause();
          this.position += 1;
          this.sync();
        }, this.delay);
      }
    } catch (error) {
      this.pause();
      this.failure();
    } finally {
      this.busy = false;
    }
  }
}

if (typeof module !== "undefined") module.exports = {Playback};
