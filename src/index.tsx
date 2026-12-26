import { ButtonItem, DropdownItem, Field, PanelSection, PanelSectionRow as Row, SliderField, ToggleField, staticClasses } from "@decky/ui";
import { callable, definePlugin, FileSelectionType, openFilePicker, toaster } from "@decky/api";
import { useEffect, useState } from "react";
import { FaWandMagicSparkles } from "react-icons/fa6";
import { configureLaunch, launchOption, promptUpdate, type Update } from "./steam";

type Settings = Record<string, string>;
type Target = { exe: string; architecture: string };
type Game = { appid: string; name: string; install_dir: string };
type Library = { games: Game[]; home: string; version: string };
type Status = { installed: boolean; integrity?: boolean; settings?: Settings; targets?: Target[]; manifest?: { directory: string; gpu?: string } };
const listGames = callable<[], Library>("list_games");
const install = callable<[string, string, string, boolean, boolean, string, boolean], { message: string }>("install");
const remove = callable<[string], { message: string; preserved: string[] }>("remove");
const getStatus = callable<[string], Status>("get_status");
const saveSettings = callable<[string, Settings], { settings: Settings }>("save_settings");
const checkUpdate = callable<[], { message?: string; version?: string; url?: string }>("check_update");
const prepareUpdate = callable<[string], Update>("prepare_update");

function Content() {
  const [library, setLibrary] = useState<Library>({ games: [], home: "", version: "" });
  const [appid, setAppid] = useState("");
  const [exe, setExe] = useState("");
  const [gpu, setGpu] = useState("");
  const [model, setModel] = useState("");
  const [replace, setReplace] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [status, setStatus] = useState<Status>();
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState("");
  const [release, setRelease] = useState<{version?: string; url?: string}>({});
  const game = library.games.find(g => g.appid === appid);
  const targets = status?.targets ?? [];
  const settings = status?.settings ?? {};

  function fail(error: unknown) {
    const text = error instanceof Error ? error.message : String(error);
    setMessage(text);
    toaster.toast({ title: "DLSSNR Manager", body: text });
  }
  async function run(label: string, action: () => Promise<void>) {
    if (busy) return;
    setBusy(label);
    try { await action(); } catch (error) { fail(error); } finally { setBusy(""); }
  }
  async function select(id: string) {
    setAppid(id); setStatus(undefined); setExe(""); setConfirmed(false); setReplace(false);
    if (!id) return;
    const next = await getStatus(id);
    setStatus(next);
    setExe(next.targets?.[0]?.exe ?? "");
  }
  async function refresh() {
    const result = await listGames();
    setLibrary(result);
    setMessage(result.games.length ? "" : "No installed Steam games found.");
    await select(result.games.some(g => g.appid === appid) ? appid : result.games[0]?.appid ?? "");
  }
  useEffect(() => { void run("Reading Steam library…", refresh); }, []);

  async function apply(download: boolean) {
    const result = await install(appid, exe, download ? "" : model, replace, confirmed, gpu, download);
    setMessage(`${result.message} ${await configureLaunch(appid, true)}`);
    await select(appid);
  }
  async function uninstall() {
    const result = await remove(appid);
    const preserved = result.preserved.length ? ` Kept ${result.preserved.length} modified files.` : "";
    setMessage(`${result.message}${preserved} ${await configureLaunch(appid, false)}`);
    await select(appid);
  }
  function update(key: string, value: string) {
    void run("Saving…", async () => {
      const result = await saveSettings(appid, { [key]: value });
      setStatus(current => current && { ...current, settings: result.settings });
      setMessage("Saved to dlssnr-amd.ini.");
    });
  }
  const slider = (key: string, label: string, min: number, max: number, step: number) =>
    <Row><SliderField label={label} disabled={!!busy} value={Number(settings[key] ?? min)} min={min} max={max} step={step}
      showValue editableValue onChange={value => update(key, String(value))} /></Row>;
  const choice = (key: string, label: string, options: string[]) =>
    <Row><DropdownItem label={label} disabled={!!busy} rgOptions={options.map(data => ({ label: data, data }))}
      selectedOption={settings[key]} onChange={({data}) => update(key, data)} /></Row>;
  const canInstall = !busy && !!exe && !!gpu && confirmed;
  return <>
    <PanelSection title="DLSSNR Manager">
      {(busy || message) && <Row><Field>{busy || message}</Field></Row>}
      {!!library.games.length && <Row><DropdownItem label="Installed Steam game" disabled={!!busy}
        rgOptions={library.games.map(g => ({ label: g.name, data: g.appid }))} selectedOption={appid}
        onChange={({data}) => void run("Scanning game…", async () => { setMessage(""); await select(data); })} /></Row>}
      <Row><ButtonItem disabled={!!busy} onClick={() => void run("Refreshing…", refresh)}>Refresh library</ButtonItem></Row>
    </PanelSection>
    {status?.installed && <PanelSection title={`DLSSNR-AMD · ${status.manifest?.gpu?.toUpperCase() ?? "RDNA4"}`}>
      <Row><Field>{status.manifest?.directory}</Field></Row>
      <Row><Field>Steam: {launchOption}</Field></Row>
      {!status.integrity && <Row><Field>Some files changed outside Decky or are missing.</Field></Row>}
      {!!settings.ApplyModel && <>
        <Row><ToggleField label="Apply neural rendering" disabled={!!busy} checked={settings.ApplyModel === "true"} onChange={v => update("ApplyModel", String(v))} /></Row>
        {slider("Intensity", "NR intensity", 0, 2, 0.05)}
        <Row><DropdownItem label="Model resolution" disabled={!!busy} rgOptions={[1, .75, .5, .25].map(data => ({label: `${data * 100}%`, data}))}
          selectedOption={Number(settings.WorkingScale)} onChange={({data}) => update("WorkingScale", String(data))} /></Row>
        {choice("Passes", "Model passes", ["1", "2"])}
        <Row><ToggleField label="Preprocess" disabled={!!busy} checked={settings.Enabled === "1"} onChange={v => update("Enabled", v ? "1" : "0")} /></Row>
        {choice("Exposure", "Exposure", ["off", "auto", "fixed"])}
        {slider("ExposureBias", "Exposure bias (EV)", -8, 8, 0.1)}
        {choice("Curve", "Display curve", ["none", "neutral", "reinhard", "filmic", "gt", "aces", "agx"])}
        {slider("Contrast", "Contrast", .5, 2, .01)}
        {slider("Saturation", "Saturation", .05, 2, .01)}
        <Row><ToggleField label="Toggle sound" disabled={!!busy} checked={settings.Sound === "1"} onChange={v => update("Sound", v ? "1" : "0")} /></Row>
      </>}
      <Row><ButtonItem disabled={!!busy} description="Close the game first." onClick={() => void run("Removing…", uninstall)}>Remove from this game</ButtonItem></Row>
    </PanelSection>}
    {status && !status.installed && <PanelSection title="Install · ReShade / Proton">
      {!targets.length ? <Row><Field>No compatible Windows EXE found.</Field></Row> : <>
        <Row><DropdownItem label="Game executable" disabled={!!busy} rgOptions={targets.map(t => ({ label: `${t.exe.slice((game?.install_dir.length ?? 0) + 1)} (${t.architecture})`, data: t.exe }))}
          selectedOption={exe} onChange={({data}) => { setExe(data); setConfirmed(false); setReplace(false); }} /></Row>
        <Row><DropdownItem label="Radeon GPU" disabled={!!busy} strDefaultLabel="Choose GPU" selectedOption={gpu}
          rgOptions={[{label: "RDNA 3 · RX 7000", data: "rdna3"}, {label: "RDNA 4 · RX 9000", data: "rdna4"}]}
          onChange={({data}) => setGpu(data)} /></Row>
        <Row><Field>Not for Steam Deck’s built-in RDNA 2 GPU. Use offline D3D10–12 games only. Empty Steam launch options will be configured automatically.</Field></Row>
        <Row><ToggleField disabled={!!busy} label="Game closed, offline, no anti-cheat" checked={confirmed} onChange={setConfirmed} /></Row>
        <Row><ToggleField disabled={!!busy} label="Back up and replace existing files" checked={replace} onChange={setReplace} /></Row>
        <Row><ButtonItem disabled={!canInstall} description="Download 310.8.0 from RankFTW/rhi-repo on GitHub (109 MB). Only if entitled to use it."
          onClick={() => void run("Downloading and verifying the model, then extracting locally. This may take several minutes…", () => apply(true))}>Download and install</ButtonItem></Row>
        <Row><ButtonItem disabled={!!busy} description={model || "Or use your own 310.8.0 DLL or ZIP."} onClick={() => void run("Choosing file…", async () => {
          const file = await openFilePicker(FileSelectionType.FILE, library.home, true, true, undefined, ["dll", "zip"]);
          setModel(file.realpath || file.path);
        })}>Choose local file</ButtonItem></Row>
        {model && <Row><ButtonItem disabled={!canInstall} onClick={() => void run("Verifying and extracting locally…", () => apply(false))}>Install local model</ButtonItem></Row>}
      </>}
    </PanelSection>}
    <PanelSection title={`Plugin updates · ${library.version}`}>
      <Row><ButtonItem disabled={!!busy} onClick={() => void run("Checking GitHub…", async () => {
        setRelease({});
        const result = await checkUpdate();
        setRelease(result); setMessage(result.message ?? `Version ${result.version} available.`);
      })}>Check GitHub for updates</ButtonItem></Row>
      {release.version && <Row><ButtonItem disabled={!!busy} description={window.DeckyBackend?.call ? "Decky will ask for confirmation." : release.url}
        onClick={() => void run("Downloading and verifying plugin…", async () => {
          await promptUpdate(await prepareUpdate(release.version!));
          setMessage("Confirm the update in Decky.");
        })}>Update to {release.version}</ButtonItem></Row>}
    </PanelSection>
  </>;
}

export default definePlugin(() => ({ name: "DLSSNR Manager", titleView: <div className={staticClasses.Title}>DLSSNR Manager</div>, content: <Content />, icon: <FaWandMagicSparkles /> }));
