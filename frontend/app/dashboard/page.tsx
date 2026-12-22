import { redirect } from "next/navigation";

// The old dashboard repeated Discover (agents) and Automations. Old links still work.
export default function DashboardPage() {
  redirect("/discover");
}
