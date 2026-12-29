import { AppShell } from "./components/AppShell";
import { EnglishView } from "./components/views/EnglishView";
import { JapaneseView } from "./components/views/JapaneseView";
import { NewsView } from "./components/views/NewsView";
import { ReviewView } from "./components/views/ReviewView";
import { StudioView } from "./components/views/StudioView";
import { TodayView } from "./components/views/TodayView";
import { AppStateProvider, useAppState } from "./context/AppStateContext";

function MainRouter() {
  const { loading, error, activeTab } = useAppState();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--db-bg)] text-sm text-[var(--db-ink-muted)]">
        正在加载今日学习包...
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--db-bg)] p-6">
        <div className="max-w-md rounded-2xl border border-[var(--db-err)]/40 bg-[var(--db-surface)] p-6 text-center">
          <h1 className="text-base font-semibold text-[var(--db-err)]">加载失败</h1>
          <p className="mt-2 text-xs text-[var(--db-ink-muted)]">{error}</p>
        </div>
      </div>
    );
  }

  return (
    <AppShell>
      {activeTab === "today" && <TodayView />}
      {activeTab === "english" && <EnglishView />}
      {activeTab === "japanese" && <JapaneseView />}
      {activeTab === "review" && <ReviewView />}
      {activeTab === "news" && <NewsView />}
      {activeTab === "studio" && <StudioView />}
    </AppShell>
  );
}

export function App() {
  return (
    <AppStateProvider>
      <MainRouter />
    </AppStateProvider>
  );
}

export default App;
