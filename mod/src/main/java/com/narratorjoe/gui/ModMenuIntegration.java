package com.narratorjoe.gui;

import com.narratorjoe.NarratorJoeClient;
import com.terraformersmc.modmenu.api.ConfigScreenFactory;
import com.terraformersmc.modmenu.api.ModMenuApi;

/** Loaded only when the optional Mod Menu is installed. */
public final class ModMenuIntegration implements ModMenuApi {
    @Override
    public ConfigScreenFactory<?> getModConfigScreenFactory() {
        return parent -> new NarratorConfigScreen(parent, NarratorJoeClient.getInstance());
    }
}
