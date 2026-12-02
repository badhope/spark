/** MVP 1.0 surface manifest.
 *
 * This is not a permanent feature-flag system: 1.0 exposes only the core
 * conversation path. When a removed panel returns, it must come back as a
 * complete versioned slice with its own tests, not as a hidden tab.
 */
export const MVP_SETTINGS_TABS = ["model", "agent", "display", "shortcuts", "security", "advanced"] as const
export const MVP_WORKBENCH_TABS = ["files", "changes"] as const
