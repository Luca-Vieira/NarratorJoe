package com.narratorjoe.sync;

import com.google.gson.JsonObject;

/**
 * Wire protocol constants and JSON envelope helpers shared between the Mod and the Python Bridge.
 */
public final class BridgeProtocol {
    public static final int PROTOCOL_VERSION = 2;

    // Mod -> Bridge message types
    public static final String MSG_HELLO = "HELLO";
    public static final String MSG_STATE_CHANGE = "STATE_CHANGE";
    public static final String MSG_LIVE_PULSE = "LIVE_PULSE";
    public static final String MSG_SNAPSHOT = "SNAPSHOT";
    public static final String MSG_CONFIG_UPDATE = "CONFIG_UPDATE";
    public static final String MSG_API_KEY_SET = "API_KEY_SET";
    public static final String MSG_API_KEY_CLEAR = "API_KEY_CLEAR";
    public static final String MSG_API_KEY_STATUS = "API_KEY_STATUS";
    public static final String MSG_TEST_NARRATION = "TEST_NARRATION";
    public static final String MSG_SAY = "SAY";
    public static final String MSG_MODEL_DOWNLOAD = "MODEL_DOWNLOAD";
    public static final String MSG_MODEL_DOWNLOAD_CANCEL = "MODEL_DOWNLOAD_CANCEL";
    public static final String MSG_MEMORY_CLEAR = "MEMORY_CLEAR";

    // Bridge -> Mod message types
    public static final String MSG_REQUEST_SNAPSHOT = "REQUEST_SNAPSHOT";
    public static final String MSG_SPEAKING_START = "SPEAKING_START";
    public static final String MSG_SPEAKING_CHUNK = "SPEAKING_CHUNK";
    public static final String MSG_SPEAKING_END = "SPEAKING_END";
    public static final String MSG_BRIDGE_STATUS = "BRIDGE_STATUS";
    public static final String MSG_API_KEY_RESULT = "API_KEY_RESULT";
    public static final String MSG_NOTICE = "NOTICE";

    private BridgeProtocol() {}

    public static JsonObject envelope(String type, String sessionId, long activeMs, JsonObject payload) {
        JsonObject msg = new JsonObject();
        msg.addProperty("protocol_version", PROTOCOL_VERSION);
        msg.addProperty("type", type);
        msg.addProperty("session_id", sessionId);
        msg.addProperty("game_active_ms", activeMs);
        msg.addProperty("wall_ms", System.currentTimeMillis());
        if (payload != null) {
            msg.add("payload", payload);
        }
        return msg;
    }
}
