package com.narratorjoe.hud;

import com.narratorjoe.config.ModConfig;
import net.fabricmc.fabric.api.client.rendering.v1.hud.HudElementRegistry;
import net.fabricmc.fabric.api.client.rendering.v1.hud.VanillaHudElements;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.util.FormattedCharSequence;

import java.util.List;

/**
 * Clean, synchronized subtitle HUD overlay registered via Minecraft 26.4's
 * {@link HudElementRegistry} and {@link GuiGraphicsExtractor}.
 */
public final class SubtitleHudOverlay {
    private static final Identifier LAYER_ID = Identifier.fromNamespaceAndPath("narratorjoe", "subtitles");
    private static final long FADE_OUT_MS = 1800L;

    private final ModConfig config;
    private volatile String activeText = "";
    private volatile boolean speaking = false;
    private volatile long endedAtWallMs = 0L;

    public SubtitleHudOverlay(ModConfig config) {
        this.config = config;
    }

    public void register() {
        HudElementRegistry.attachElementBefore(VanillaHudElements.CHAT, LAYER_ID, this::extract);
    }

    public void onSpeakingStart(String text) {
        if (text == null) return;
        this.activeText = text.trim();
        this.speaking = true;
        this.endedAtWallMs = 0L;
    }

    public void onSpeakingChunk(String fullOrChunkText, boolean append) {
        if (fullOrChunkText == null || fullOrChunkText.isBlank()) return;
        if (append && !this.activeText.isEmpty()) {
            this.activeText = (this.activeText + " " + fullOrChunkText.trim()).trim();
        } else {
            this.activeText = fullOrChunkText.trim();
        }
        this.speaking = true;
        this.endedAtWallMs = 0L;
    }

    public void onSpeakingEnd() {
        this.speaking = false;
        this.endedAtWallMs = System.currentTimeMillis();
    }

    /** Text being spoken right now, or an empty string. */
    public String getActiveText() {
        return speaking ? activeText : "";
    }

    public void clear() {
        this.activeText = "";
        this.speaking = false;
        this.endedAtWallMs = 0L;
    }

    private void extract(GuiGraphicsExtractor graphics) {
        if (!config.subtitlesEnabled) return;
        String text = this.activeText;
        if (text == null || text.isEmpty()) return;

        float alpha = 1.0f;
        if (!speaking) {
            long elapsed = System.currentTimeMillis() - endedAtWallMs;
            if (elapsed >= FADE_OUT_MS) {
                this.activeText = "";
                return;
            }
            alpha = Math.max(0.0f, 1.0f - (elapsed / (float) FADE_OUT_MS));
        }

        Minecraft mc = Minecraft.getInstance();
        if (mc == null) return;

        Font font = mc.font;
        int screenWidth = graphics.guiWidth();
        int screenHeight = graphics.guiHeight();
        int maxTextWidth = Math.min(440, (int) (screenWidth * 0.72));

        List<FormattedCharSequence> lines = font.split(Component.literal(text), maxTextWidth);
        if (lines.isEmpty()) return;

        int lineHeight = font.lineHeight + 2;
        int boxWidth = 0;
        for (FormattedCharSequence line : lines) {
            boxWidth = Math.max(boxWidth, font.width(line));
        }

        int padX = 10;
        int padY = 6;
        int totalHeight = padY * 2 + (lines.size() * lineHeight);
        int totalWidth = boxWidth + padX * 2;

        int x0 = (screenWidth - totalWidth) / 2;
        int y0 = screenHeight - 64 - totalHeight;
        if (y0 < 12) y0 = 12;

        int bgAlpha = (int) (170 * alpha) & 0xFF;
        int borderAlpha = (int) (210 * alpha) & 0xFF;
        int textAlpha = Math.max(8, (int) (255 * alpha)) & 0xFF;

        int bgColor = (bgAlpha << 24) | 0x10131A;
        int accentColor = (borderAlpha << 24) | (speaking ? 0xF5B942 : 0x7A869A);
        int textColor = (textAlpha << 24) | 0xF4F6FA;

        // Background box + left gold speaking accent bar
        graphics.fill(x0, y0, x0 + totalWidth, y0 + totalHeight, bgColor);
        graphics.fill(x0, y0, x0 + 3, y0 + totalHeight, accentColor);

        int ty = y0 + padY;
        for (FormattedCharSequence line : lines) {
            int lw = font.width(line);
            int lx = x0 + (totalWidth - lw) / 2;
            graphics.text(font, line, lx, ty, textColor, true);
            ty += lineHeight;
        }
    }
}
