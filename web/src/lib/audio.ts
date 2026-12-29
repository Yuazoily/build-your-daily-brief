/**
 * Singleton Audio & Voice Recording Hub:
 * Enforces strict mutual exclusion across all audio players and MediaRecorder instances.
 */

type StopCallback = () => void;

class AudioHub {
  private activeAudio: HTMLAudioElement | null = null;
  private activeStopAudio: StopCallback | null = null;
  private activeStopRecorder: StopCallback | null = null;
  private generation = 0;

  nextGeneration(): number {
    this.generation += 1;
    return this.generation;
  }

  getGeneration(): number {
    return this.generation;
  }

  registerAudio(el: HTMLAudioElement, onStop: StopCallback): number {
    this.stopAll();
    const gen = this.nextGeneration();
    this.activeAudio = el;
    this.activeStopAudio = onStop;
    return gen;
  }

  registerRecorder(onStop: StopCallback): number {
    this.stopAll();
    const gen = this.nextGeneration();
    this.activeStopRecorder = onStop;
    return gen;
  }

  clearAudio(el: HTMLAudioElement): void {
    if (this.activeAudio === el) {
      this.activeAudio = null;
      this.activeStopAudio = null;
    }
  }

  clearRecorder(onStop: StopCallback): void {
    if (this.activeStopRecorder === onStop) {
      this.activeStopRecorder = null;
    }
  }

  stopAll(): void {
    this.generation += 1;
    if (this.activeAudio) {
      try {
        this.activeAudio.pause();
      } catch {
        // ignore
      }
      this.activeAudio = null;
    }
    if (this.activeStopAudio) {
      const fn = this.activeStopAudio;
      this.activeStopAudio = null;
      fn();
    }
    if (this.activeStopRecorder) {
      const fn = this.activeStopRecorder;
      this.activeStopRecorder = null;
      fn();
    }
  }
}

export const audioHub = new AudioHub();
