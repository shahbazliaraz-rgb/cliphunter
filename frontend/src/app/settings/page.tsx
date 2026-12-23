"use client";
import * as React from "react";
import { useTheme } from "next-themes";
import { AudioLines, Bot, Cpu, Eye, HardDrive, Mic, MessageSquare, Moon, Sun, CheckCircle2, XCircle, Loader2, Link2, Upload, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Segmented } from "@/components/ui/segmented";
import { Progress } from "@/components/ui/progress";
import { PageHeader } from "@/components/common";
import { api, API_URL, type SystemInfo } from "@/lib/api";
import { SIGNAL_COLORS } from "@/lib/categories";
import { useConnected } from "@/lib/events";

const ICONS: Record<string, React.ComponentType<{ className?: string }>> = { audio: AudioLines, chat: MessageSquare, transcript: Mic, visual: Eye };

function Status({ ok, children }: { ok: boolean; children: React.ReactNode }) {
  return (
    <div className="flex items-center gap-2 text-sm">
      {ok ? <CheckCircle2 className="size-4 text-success" /> : <XCircle className="size-4 text-warning" />}
      {children}
    </div>
  );
}

function ImportCard({ saved, onChange }: { saved: boolean; onChange: (v: boolean) => void }) {
  const input = React.useRef<HTMLInputElement>(null);
  const run = async (f: () => Promise<{ import_cookies: boolean }>, ok: string) => {
    try { onChange((await f()).import_cookies); toast.success(ok); } catch (e) { toast.error((e as Error).message); }
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><Link2 className="size-4 text-primary" /> Import by link</CardTitle>
        <CardDescription>YouTube, Twitch, Kick and most other video sites work without setup. Cookies are only needed when a site asks to sign in or to confirm you&apos;re not a bot.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-3">
        <input ref={input} type="file" accept=".txt" hidden onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (!f) return;
          const form = new FormData();
          form.append("file", f);
          run(() => api.put("/api/import-cookies", form), "Cookies saved");
        }} />
        <Status ok={saved}>{saved ? "Your cookies are used for imports" : "No cookies added"}</Status>
        <div className="ml-auto flex gap-2">
          {saved && <Button size="sm" variant="ghost" onClick={() => run(() => api.del("/api/import-cookies"), "Cookies removed")}><Trash2 /> Remove</Button>}
          <Button size="sm" variant="outline" onClick={() => input.current?.click()}><Upload /> {saved ? "Replace cookies.txt" : "Add cookies.txt"}</Button>
        </div>
        <p className="w-full text-xs text-muted-foreground">Export the file with a browser extension that saves cookies in Netscape format. It gives access to your account, so it stays on this server and is never shown again.</p>
      </CardContent>
    </Card>
  );
}

export default function SettingsPage() {
  const [sys, setSys] = React.useState<SystemInfo | null>(null);
  const [err, setErr] = React.useState<string | null>(null);
  const { theme, setTheme } = useTheme();
  const connected = useConnected();
  React.useEffect(() => { api.system().then(setSys).catch((e) => setErr(e.message)); }, []);
  const hw = sys && !sys.encoder.startsWith("lib");

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6 lg:p-8">
      <PageHeader title="Settings" description="System status and engine configuration. Server-side settings live in .env." />
      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Appearance</CardTitle><CardDescription>Dark is tuned for long editing sessions.</CardDescription></CardHeader>
          <CardContent>
            <Segmented id="theme" value={(theme as "dark" | "light") ?? "dark"} onChange={setTheme}
              options={[{ value: "dark", label: "Dark", icon: <Moon /> }, { value: "light", label: "Light", icon: <Sun /> }]} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Connection</CardTitle><CardDescription className="font-mono text-xs">{API_URL}</CardDescription></CardHeader>
          <CardContent className="space-y-2">
            <Status ok={!err && !!sys}>{err ? `API unreachable: ${err}` : sys ? "API reachable" : "Checking…"}</Status>
            <Status ok={connected}>{connected ? "Live updates (WebSocket) connected" : "Live updates reconnecting…"}</Status>
          </CardContent>
        </Card>
      </div>
      {!sys ? (
        !err && <div className="grid h-40 place-items-center"><Loader2 className="size-5 animate-spin text-muted-foreground" /></div>
      ) : (
        <>
          <div className="grid gap-4 md:grid-cols-3">
            <Card>
              <CardHeader><CardTitle className="flex items-center gap-2"><Bot className="size-4 text-primary" /> AI (Claude)</CardTitle></CardHeader>
              <CardContent className="space-y-2">
                <Status ok={sys.claude.enabled}>{sys.claude.enabled ? "Connected" : "No API key — heuristic mode"}</Status>
                <div className="text-xs text-muted-foreground">Model <span className="font-mono text-foreground">{sys.claude.model}</span> · effort {sys.claude.effort}</div>
                {!sys.claude.enabled && <div className="text-xs text-muted-foreground">Set <span className="font-mono">ANTHROPIC_API_KEY</span> in <span className="font-mono">.env</span> for transcript moment detection, explanations, titles and hashtags.</div>}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle className="flex items-center gap-2"><Mic className="size-4 text-primary" /> Transcription</CardTitle></CardHeader>
              <CardContent className="space-y-2">
                <Status ok={true}>faster-whisper <span className="font-mono">{sys.whisper.model}</span></Status>
                <Status ok={sys.whisper.cuda_devices > 0}>{sys.whisper.cuda_devices > 0 ? `${sys.whisper.cuda_devices} CUDA GPU(s)` : "CPU (int8) — a GPU is ~10× faster"}</Status>
                <div className="text-xs text-muted-foreground">Word-level timestamps · EN / RU / AZ</div>
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle className="flex items-center gap-2"><Cpu className="size-4 text-primary" /> Video encoder</CardTitle></CardHeader>
              <CardContent className="space-y-2">
                <Status ok={!!hw}>{hw ? "Hardware accelerated" : "Software (libx264)"}</Status>
                <div className="font-mono text-xs">{sys.encoder}</div>
                {!hw && <div className="text-xs text-muted-foreground">NVENC, QuickSync and VideoToolbox are picked automatically when available.</div>}
              </CardContent>
            </Card>
          </div>
          <ImportCard saved={sys.import_cookies} onChange={(v) => setSys({ ...sys, import_cookies: v })} />
          <Card>
            <CardHeader><CardTitle>Detection engine</CardTitle><CardDescription>Each signal is an independent module; their scores are fused with per-project weights (Tuning tab in the editor).</CardDescription></CardHeader>
            <CardContent className="grid gap-3 md:grid-cols-2">
              {sys.detectors.map((d) => {
                const Icon = ICONS[d.name] ?? Eye;
                return (
                  <div key={d.name} className="flex gap-3 rounded-lg border p-3">
                    <div className="grid size-9 shrink-0 place-items-center rounded-lg" style={{ background: `${SIGNAL_COLORS[d.name]}22`, color: SIGNAL_COLORS[d.name] }}><Icon className="size-4" /></div>
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-2 text-sm font-medium">{d.label} <Badge variant="outline">v{d.version}</Badge><Badge variant="secondary">weight {d.default_weight}</Badge></div>
                      <div className="text-xs text-muted-foreground">{d.description}</div>
                    </div>
                  </div>
                );
              })}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle className="flex items-center gap-2"><HardDrive className="size-4 text-primary" /> Storage</CardTitle></CardHeader>
            <CardContent className="space-y-2">
              <Progress value={1 - sys.disk.free_gb / Math.max(1, sys.disk.total_gb)} />
              <div className="text-xs text-muted-foreground">{sys.disk.free_gb} GB free of {sys.disk.total_gb} GB · uploads in {Math.round(sys.upload_chunk_size / 1048576)} MB resumable chunks</div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
