/** Decides when the scene should drop to its low-power mode, from measured frame times. */

export const SAMPLE_FRAMES = 120;
export const SLOW_FRAME_MILLISECONDS = 25; // below 40 fps on average

export class FrameBudget {
    private samples: number[] = [];

    /** Adds one frame's duration. Returns true once, when enough slow frames were seen. */
    add(frameMilliseconds: number): boolean {
        if (this.samples.length >= SAMPLE_FRAMES) {
            return false;
        }
        this.samples.push(frameMilliseconds);
        if (this.samples.length < SAMPLE_FRAMES) {
            return false;
        }
        const sorted = [...this.samples].sort((left, right) => left - right);
        const median = sorted[Math.floor(sorted.length / 2)];
        return median > SLOW_FRAME_MILLISECONDS;
    }
}
