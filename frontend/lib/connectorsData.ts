/**
 * Connector catalog shown in the Connectors modal.
 *
 * IDs are lowercase letters/digits so they match the backend provider names
 * (`/api/integrations/{provider}`) and the cases in components/ConnectorIcon.tsx.
 * Tool lists come from the backend (`GET /api/integrations/{provider}/tools`);
 * the local tools below are only a fallback when the backend cannot be reached.
 */

export interface ConnectorApp {
  id: string;
  name: string;
  description: string;
  category: string;
  connected: boolean;
  toolCount: number;
}

export interface ConnectorTool {
  id: string;
  name: string;
  description: string;
  category?: string;
  enabled: boolean;
}

type AppSeed = Omit<ConnectorApp, "connected">;

const APPS: AppSeed[] = [
  // Google
  { id: "gmail", name: "Gmail", description: "Read, search, draft and send email", category: "Communication", toolCount: 12 },
  { id: "googledocs", name: "Google Docs", description: "Create, edit and format documents", category: "Productivity", toolCount: 43 },
  { id: "googlesheets", name: "Google Sheets", description: "Read and update spreadsheets", category: "Productivity", toolCount: 8 },
  { id: "googledrive", name: "Google Drive", description: "Find, upload and share files", category: "Storage", toolCount: 8 },
  { id: "googlecalendar", name: "Google Calendar", description: "Schedule and manage events", category: "Productivity", toolCount: 8 },
  { id: "youtube", name: "YouTube", description: "Search videos and manage your channel", category: "Social", toolCount: 8 },
  // Communication
  { id: "slack", name: "Slack", description: "Post messages and read channels", category: "Communication", toolCount: 8 },
  { id: "discord", name: "Discord", description: "Send messages to servers and channels", category: "Communication", toolCount: 8 },
  { id: "microsoftteams", name: "Microsoft Teams", description: "Chat and channel messages", category: "Communication", toolCount: 8 },
  { id: "outlook", name: "Outlook", description: "Email and calendar from Microsoft 365", category: "Communication", toolCount: 8 },
  { id: "whatsapp", name: "WhatsApp", description: "Send messages to customers", category: "Communication", toolCount: 8 },
  { id: "zoom", name: "Zoom", description: "Create and list meetings", category: "Communication", toolCount: 8 },
  { id: "mailchimp", name: "Mailchimp", description: "Audiences and email campaigns", category: "Marketing", toolCount: 8 },
  // Developer
  { id: "github", name: "GitHub", description: "Issues, pull requests and repositories", category: "Developer", toolCount: 10 },
  { id: "bitbucket", name: "Bitbucket", description: "Repositories and pull requests", category: "Developer", toolCount: 8 },
  { id: "linear", name: "Linear", description: "Issues, projects and cycles", category: "Developer", toolCount: 8 },
  { id: "jira", name: "Jira", description: "Track issues and sprints", category: "Developer", toolCount: 8 },
  { id: "sentry", name: "Sentry", description: "Errors and performance issues", category: "Developer", toolCount: 8 },
  { id: "supabase", name: "Supabase", description: "Query tables and manage storage", category: "Developer", toolCount: 10 },
  { id: "snowflake", name: "Snowflake", description: "Run warehouse queries", category: "Data", toolCount: 8 },
  { id: "airtable", name: "Airtable", description: "Bases, tables and records", category: "Data", toolCount: 8 },
  // Work management
  { id: "notion", name: "Notion", description: "Pages, databases and notes", category: "Productivity", toolCount: 8 },
  { id: "asana", name: "Asana", description: "Tasks and projects", category: "Productivity", toolCount: 8 },
  { id: "clickup", name: "ClickUp", description: "Tasks, docs and goals", category: "Productivity", toolCount: 8 },
  { id: "figma", name: "Figma", description: "Files, comments and components", category: "Design", toolCount: 8 },
  { id: "canvas", name: "Canvas", description: "Courses and assignments", category: "Education", toolCount: 8 },
  { id: "dropbox", name: "Dropbox", description: "Files and shared folders", category: "Storage", toolCount: 8 },
  // Business
  { id: "hubspot", name: "HubSpot", description: "Contacts, deals and companies", category: "CRM", toolCount: 8 },
  { id: "shopify", name: "Shopify", description: "Products, orders and customers", category: "Commerce", toolCount: 8 },
  { id: "stripe", name: "Stripe", description: "Payments, customers and invoices", category: "Commerce", toolCount: 8 },
  // Social
  { id: "linkedin", name: "LinkedIn", description: "Share posts and read your profile", category: "Social", toolCount: 8 },
  { id: "twitter", name: "X (Twitter)", description: "Post and search tweets", category: "Social", toolCount: 8 },
  { id: "reddit", name: "Reddit", description: "Search and post to communities", category: "Social", toolCount: 8 },
];

export const ALL_CONNECTOR_APPS: ConnectorApp[] = APPS.map((a) => ({ ...a, connected: false }));

export const CONNECTOR_STATS = {
  total: ALL_CONNECTOR_APPS.length,
  categories: Array.from(new Set(ALL_CONNECTOR_APPS.map((a) => a.category))).sort(),
};

/** Case-insensitive search over name, description and category. */
export function searchApps(query: string, apps: ConnectorApp[] = ALL_CONNECTOR_APPS): ConnectorApp[] {
  const q = query.trim().toLowerCase();
  if (!q) return apps;
  return apps.filter(
    (a) =>
      a.name.toLowerCase().includes(q) ||
      a.description.toLowerCase().includes(q) ||
      a.category.toLowerCase().includes(q)
  );
}

/** Generic tools used only when the backend tool catalog is unavailable. */
export function getToolsForConnector(connectorId: string): ConnectorTool[] {
  const app = ALL_CONNECTOR_APPS.find((a) => a.id === connectorId);
  const name = app?.name ?? connectorId;
  return [
    { id: "search_items", name: `Search ${name}`, description: `Search records in ${name} using keywords`, category: "reading", enabled: true },
    { id: "get_item", name: "Get item details", description: `Read one item from ${name} by its ID`, category: "reading", enabled: true },
    { id: "list_items", name: "List recent items", description: `List the most recent items in ${name}`, category: "reading", enabled: true },
    { id: "create_item", name: "Create item", description: `Create a new item in ${name}`, category: "writing", enabled: false },
    { id: "update_item", name: "Update item", description: `Update an existing item in ${name}`, category: "writing", enabled: false },
    { id: "delete_item", name: "Delete item", description: `Delete an item in ${name}`, category: "writing", enabled: false },
  ];
}
