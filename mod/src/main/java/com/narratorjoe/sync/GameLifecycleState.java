package com.narratorjoe.sync;

/**
 * Explicit lifecycle state of the Minecraft client so the bridge never confuses
 * a paused game (ESC) or loading screen with a hung mod.
 */
public enum GameLifecycleState {
    IN_MENU,
    LOADING,
    ACTIVE,
    PAUSED_ESC,
    PAUSED_USER
}
