/** MVP surface manifest.
 *
 * This is not a permanent feature-flag system. 1.2 added the terminal tab and
 * 1.3 adds the browser viewport, each as a complete slice with explicit failure
 * state and tests. Other removed panels still must not return as hidden tabs.
 */
export const MVP_SETTINGS_TABS = ["model", "agent", "display", "shortcuts", "security", "advanced"] as const
export const MVP_WORKBENCH_TABS = ["files", "changes", "terminal", "browser"] as const
