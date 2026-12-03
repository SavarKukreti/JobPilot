import { useEffect, useState } from "react";
import { api, type AppSettings } from "./api";
import { Sidebar } from "./components/Sidebar";
import { ClaudeProvider } from "./lib/claude";
import { ROUTES, useRoute } from "./lib/router";
import { ResumesPage } from "./pages/resumes/ResumesPage";
import { FollowupsPage } from "./pages/FollowupsPage";
import { InsightsPage } from "./pages/InsightsPage";
import { RunsPage } from "./pages/RunsPage";
import { TodayPage } from "./pages/TodayPage";
import { TrackerPage } from "./pages/TrackerPage";
import { SettingsPage } from "./pages/settings/SettingsPage";

export default function App() {
  const route = useRoute();
  const [settings, setSettings] = useState<AppSettings | null>(null);

  useEffect(() => {
    api.settings().then(setSettings).catch(() => setSettings(null));
  }, []);

  useEffect(() => {
    const label = ROUTES.find((r) => r.id === route)?.label ?? "JobPilot";
    document.title = `${label} · JobPilot`;
    document.getElementById("main")?.scrollTo(0, 0);
    window.scrollTo(0, 0);
  }, [route]);

  return (
    <ClaudeProvider>
      <div className="h-full md:flex md:overflow-hidden">
        <Sidebar route={route} runTime={settings?.general.run_time} timezone={settings?.general.timezone} />
        <main id="main" className="min-w-0 flex-1 px-5 py-8 sm:px-10 md:h-full md:overflow-y-auto md:py-12 lg:px-14">
          <div className="mx-auto w-full max-w-[1200px]">
          {route === "settings" ? (
            <SettingsPage onSaved={setSettings} />
          ) : route === "runs" ? (
            <RunsPage timeZone={settings?.general.timezone} />
          ) : route === "resumes" ? (
            <ResumesPage timeZone={settings?.general.timezone} />
          ) : route === "today" ? (
            <TodayPage settings={settings} />
          ) : route === "tracker" ? (
            <TrackerPage settings={settings} />
          ) : route === "followups" ? (
            <FollowupsPage settings={settings} />
          ) : route === "insights" ? (
            <InsightsPage settings={settings} />
          ) : null}
          </div>
        </main>
      </div>
    </ClaudeProvider>
  );
}
