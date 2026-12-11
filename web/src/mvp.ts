/** MVP surface manifest.
 *
 * This is not a permanent feature-flag system. 1.2 added the terminal tab,
 * 1.3 added the browser viewport and 1.4 adds MCP server management, each as a
 * complete slice with explicit failure state and tests. Other removed panels
 * still must not return as hidden tabs.
 */
export const MVP_SETTINGS_TABS = ["model", "agent", "memory", "knowledge", "display", "shortcuts", "security", "hooks", "mcp", "advanced"] as const
export const MVP_WORKBENCH_TABS = ["files", "code", "changes", "terminal", "browser", "run", "delivery", "autopilot", "teams", "evidence"] as const
