/**
 * Connector catalog shown in the Connectors modal.
 *
 * IDs are lowercase letters/digits so they match the backend provider names
 * (`/api/integrations/{provider}`) and the cases in components/ConnectorIcon.tsx.
 * Which of these really work, and their tools, comes from the backend.
 */

export interface ConnectorApp {
  id: string;
  name: string;
  description: string;
  category: string;
  connected: boolean;
  /** Set from the server's catalog. Apps without it are shown as "Coming soon". */
  supported: boolean;
  account?: string | null;
}

export interface ConnectorTool {
  id: string;
  name: string;
  description: string;
  category?: string;
  enabled: boolean;
}

type AppSeed = Omit<ConnectorApp, "connected" | "supported">;

const APPS: AppSeed[] = [
  // Google
  { id: "gmail", name: "Gmail", description: "Send emails you approve", category: "Communication" },
  { id: "googledocs", name: "Google Docs", description: "Create, edit and format documents", category: "Productivity" },
  { id: "googlesheets", name: "Google Sheets", description: "Read and update spreadsheets", category: "Productivity" },
  { id: "googledrive", name: "Google Drive", description: "Find, upload and share files", category: "Storage" },
  { id: "googlecalendar", name: "Google Calendar", description: "Schedule and manage events", category: "Productivity" },
  { id: "youtube", name: "YouTube", description: "Search videos and manage your channel", category: "Social" },
  // Communication
  { id: "slack", name: "Slack", description: "Post messages you approve", category: "Communication" },
  { id: "discord", name: "Discord", description: "Send messages to servers and channels", category: "Communication" },
  { id: "microsoftteams", name: "Microsoft Teams", description: "Chat and channel messages", category: "Communication" },
  { id: "outlook", name: "Outlook", description: "Email and calendar from Microsoft 365", category: "Communication" },
  { id: "whatsapp", name: "WhatsApp", description: "Send messages to customers", category: "Communication" },
  { id: "zoom", name: "Zoom", description: "Create and list meetings", category: "Communication" },
  { id: "mailchimp", name: "Mailchimp", description: "Audiences and email campaigns", category: "Marketing" },
  // Developer
  { id: "github", name: "GitHub", description: "List issues, create ones you approve", category: "Developer" },
  { id: "bitbucket", name: "Bitbucket", description: "Repositories and pull requests", category: "Developer" },
  { id: "linear", name: "Linear", description: "Issues, projects and cycles", category: "Developer" },
  { id: "jira", name: "Jira", description: "Track issues and sprints", category: "Developer" },
  { id: "sentry", name: "Sentry", description: "Errors and performance issues", category: "Developer" },
  { id: "supabase", name: "Supabase", description: "Query tables and manage storage", category: "Developer" },
  { id: "snowflake", name: "Snowflake", description: "Run warehouse queries", category: "Data" },
  { id: "airtable", name: "Airtable", description: "Bases, tables and records", category: "Data" },
  // Work management
  { id: "notion", name: "Notion", description: "Create pages you approve", category: "Productivity" },
  { id: "asana", name: "Asana", description: "Tasks and projects", category: "Productivity" },
  { id: "clickup", name: "ClickUp", description: "Tasks, docs and goals", category: "Productivity" },
  { id: "figma", name: "Figma", description: "Files, comments and components", category: "Design" },
  { id: "canvas", name: "Canvas", description: "Courses and assignments", category: "Education" },
  { id: "dropbox", name: "Dropbox", description: "Files and shared folders", category: "Storage" },
  // Business
  { id: "hubspot", name: "HubSpot", description: "Contacts, deals and companies", category: "CRM" },
  { id: "shopify", name: "Shopify", description: "Products, orders and customers", category: "Commerce" },
  { id: "stripe", name: "Stripe", description: "Payments, customers and invoices", category: "Commerce" },
  // Social
  { id: "linkedin", name: "LinkedIn", description: "Share posts and read your profile", category: "Social" },
  { id: "twitter", name: "X (Twitter)", description: "Post and search tweets", category: "Social" },
  { id: "reddit", name: "Reddit", description: "Search and post to communities", category: "Social" },
];

export const ALL_CONNECTOR_APPS: ConnectorApp[] = APPS.map((a) => ({ ...a, connected: false, supported: false }));
