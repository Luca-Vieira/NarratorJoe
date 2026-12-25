package com.narratorjoe.sync;

/**
 * Game-active monotonic clock.
 * Advances ONLY while the game is in {@link GameLifecycleState#ACTIVE} (not paused on ESC,
 * not loading, and not in menus). Eliminates phantom pause-duration windows.
 */
public final class ActiveClock {
    private long activeMs = 0L;
    private long lastTickWallMs = 0L;
    private boolean running = false;

    public synchronized void reset() {
        this.activeMs = 0L;
        this.lastTickWallMs = 0L;
        this.running = false;
    }

    public synchronized void onLifecycleState(GameLifecycleState state, long nowWallMs) {
        if (state == GameLifecycleState.ACTIVE) {
            if (!running) {
                running = true;
                lastTickWallMs = nowWallMs;
            } else {
                long delta = nowWallMs - lastTickWallMs;
                // Cap huge GC/lag spikes to 250ms per tick so clocks never jump wildly
                if (delta > 0) {
                    activeMs += Math.min(delta, 250L);
                }
                lastTickWallMs = nowWallMs;
            }
        } else {
            running = false;
            lastTickWallMs = nowWallMs;
        }
    }

    public synchronized long nowActiveMs() {
        return activeMs;
    }

    public synchronized boolean isRunning() {
        return running;
    }
}
