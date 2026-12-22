import { getOverview } from "@/lib/db";
import { Dashboard } from "./dashboard";

export const dynamic = "force-dynamic";

export default async function Page() {
  const overview = await getOverview();
  return <Dashboard overview={overview} />;
}
