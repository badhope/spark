/** MVP 1.0 surface manifest.
 *
 * This is not a permanent feature-flag system: 1.0 exposes only the core
 * conversation path. Advanced settings/workbench panels stay in the codebase
 * for the next minors, but get no entry point here. When a panel is re-added,
 * it must arrive with its own versioned slice, not by re-enabling a hidden tab.
 */
export const MVP_SETTINGS_GROUP_KEYS = ["model", "appearance", "system"] as const
export const MVP_SETTINGS_TABS = ["model", "agent", "display", "shortcuts", "security", "advanced"] as const
export const MVP_WORKBENCH_TABS = ["files", "changes"] as const
