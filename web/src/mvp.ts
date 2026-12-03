/** MVP surface manifest.
 *
 * This is not a permanent feature-flag system. 1.2 adds the terminal tab as a
 * complete versioned slice: real PTY, explicit failure state and tests. Other
 * removed panels still must not return as hidden tabs.
 */
export const MVP_SETTINGS_TABS = ["model", "agent", "display", "shortcuts", "security", "advanced"] as const
export const MVP_WORKBENCH_TABS = ["files", "changes", "terminal"] as const
