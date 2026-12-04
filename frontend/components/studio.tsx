"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  Activity, ArrowDownToLine, ArrowLeft, ArrowRight, ArrowUpRight, AudioLines, CircleAlert,
  Clock3, Facebook, Film, FolderOpen, HardDrive, Instagram, LayoutDashboard,
  LayoutTemplate, Link2, LoaderCircle, LogOut, Menu, Plus, Radio, ScanLine, Scissors,
  Send, Settings, SlidersHorizontal, UploadCloud, UsersRound, Video, X, Youtube, Zap,
} from "lucide-react";
import { Button } from "./ui/button";
import { YouTubePreview } from "./youtube-preview";

const navigation = [
  { label: "Dashboard", path: "", icon: LayoutDashboard },
  { label: "Crear clips", path: "crear", icon: Scissors },
  { label: "Videos automáticos", path: "historias", icon: Video },
  { label: "Directos en vivo", path: "directos", icon: Radio },
  { label: "Streamers monitoreados", path: "streamers", icon: UsersRound },
  { label: "Mis clips", path: "clips", icon: Film },
  { label: "Plantillas", path: "plantillas", icon: LayoutTemplate },
  { label: "Editor de video", path: "editor", icon: SlidersHorizontal },
  { label: "Integraciones", path: "integraciones", icon: Link2 },
  { label: "Publicaciones", path: "publicaciones", icon: Send },
  { label: "Automatizaciones", path: "automatizaciones", icon: Zap },
  { label: "Configuración", path: "configuracion", icon: Settings },
];

const states = {
  uploading: "Subiendo", queued: "En cola", validating: "Validando MP4", analyzing: "Buscando momentos",
  rendering: "Renderizando", saving: "Guardando clips", ready: "Completado",
  no_matches: "Sin momentos seleccionados", failed: "Fallido",
} as const;
type Status = keyof typeof states;
type Highlight = { number: number; start: number; score: number };
type Job = {
  id: string; title: string; status: Status; start: number; duration: number; aspect: string;
  mode: "manual" | "automatic" | "story"; clips: Highlight[]; min_score: number;
  story_source: string | null;
  resolution: number; template: string; input_bytes: number; output_bytes: number; error: string | null;
  created_at: string; started_at: string | null; finished_at: string | null; deleted_at: string | null;
};
type Stats = {
  generated: number; failed: number; active: number; storage_bytes: number; average_seconds: number | null;
  live: number; published: number; streamers: number; by_platform: Record<string, number>;
};
type Session = { max_upload_mb: number; max_source_seconds: number; max_resolution: number; max_auto_clips: number; stories_enabled: boolean };
const platforms = [
  { name: "Facebook", icon: Facebook, copy: "Páginas de Facebook y publicación de Reels", color: "blue" },
  { name: "Instagram", icon: Instagram, copy: "Cuentas profesionales y publicación de Reels", color: "purple" },
  { name: "YouTube", icon: Youtube, copy: "Canales autorizados y subida de Shorts", color: "red" },
];
const templates = [
  { id: "original", name: "Video original", copy: "Conserva el fotograma completo con fondo desenfocado." },
  { id: "center", name: "Recorte centrado", copy: "Llena el lienzo con la zona central del video." },
  { id: "gameplay", name: "Solo gameplay", copy: "Recorta la zona de juego mediante regiones configurables." },
  { id: "stack", name: "Cámara y gameplay", copy: "Compone la cámara arriba y el juego abajo." },
  { id: "camera", name: "Solo streamer", copy: "Encuadra únicamente la región de la cámara." },
  { id: "smart", name: "Encuadre inteligente", copy: "Mantiene sujetos o regiones importantes a la vista." },
  { id: "custom", name: "Personalizada", copy: "Define las regiones y su disposición." },
];

class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch("/api/" + path, { cache: "no-store", ...options });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new ApiError(typeof result.detail === "string" ? result.detail : "Revisa los datos e inténtalo de nuevo.", response.status);
  }
  return result as T;
}

const action = { "X-ClipFlow-Action": "1" };
function json(data: object): RequestInit {
  return { method: "POST", headers: { ...action, "Content-Type": "application/json" }, body: JSON.stringify(data) };
}
const size = (bytes: number) => bytes === 0 ? "0 MB" : `${(bytes / 1024 ** 2).toLocaleString("es", { maximumFractionDigits: 2 })} MB`;
const date = (value: string) => new Date(value).toLocaleString("es", { dateStyle: "short", timeStyle: "short" });
const href = (path: string) => "/dashboard" + (path ? "/" + path : "");

function Logo() {
  return <Link href={href("")} className="brand"><span className="brand-icon"><Scissors size={21} /></span>
    <span>ClipFlow <b>AI</b><small>ESTUDIO DE CLIPS</small></span></Link>;
}

function HeroArt() {
  return <div className="hero-art" aria-hidden="true">
    <div className="art-grid" />
    <div className="edit-preview">
      <div className="edit-toolbar"><span/><span/><span/><ScanLine size={13}/></div>
      <div className="art-scene"><div className="scene-glow" /><div className="scene-hills" />
        <div className="crop-box"><i/><i/><i/><i/><span><Video size={14}/></span></div></div>
      <div className="art-timeline">{Array.from({ length: 36 }, (_, i) => <i key={i} style={{ height: `${7 + ((i * 19 + i % 7 * 4) % 23)}px` }} />)}</div>
      <div className="playhead" />
    </div>
    <div className="art-chip art-chip-top"><Scissors size={17}/></div>
    <div className="art-chip art-chip-bottom"><AudioLines size={19}/></div>
  </div>;
}

function Empty({ title, copy }: { title: string; copy: string }) {
  return <div className="empty"><span><FolderOpen size={23}/></span><strong>{title}</strong><p>{copy}</p></div>;
}
function Notice({ text }: { text: string }) {
  return <div className="notice"><CircleAlert size={17}/><span>{text}</span></div>;
}
function StatusBadge({ status }: { status: Status }) {
  return <span className={`status status-${status}`}><i/>{states[status]}</span>;
}

function SourceForm({ onUpload }: { onUpload?: () => void }) {
  const [answer, setAnswer] = useState<{ platform?: string; video_id?: string | null; message: string }>();
  const [busy, setBusy] = useState(false);
  async function check(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const url = new FormData(event.currentTarget).get("url");
    setBusy(true);
    setAnswer(undefined);
    try { setAnswer(await api("sources/check", json({ url }))); }
    catch (error) { setAnswer({ message: (error as Error).message }); }
    finally { setBusy(false); }
  }
  return <section className="panel import-panel">
    <div className="section-heading"><span className="tile-icon blue"><Link2 size={19}/></span><div><h2>Abrir enlace de video</h2><p>Reproduce un video de YouTube o identifica la plataforma de un directo.</p></div></div>
    <form className="source-form" onSubmit={check}>
      <label className="sr-only" htmlFor="source-url">Enlace del video</label>
      <div className="link-field"><Link2 size={17}/><input id="source-url" name="url" placeholder="https://youtube.com/watch?v=…" type="url" required maxLength={2048}/></div>
      <Button variant="outline" disabled={busy}>{busy ? "Abriendo…" : "Abrir enlace"}<ArrowRight size={16}/></Button>
    </form>
    <div aria-live="polite">{answer && !answer.video_id && <Notice text={answer.message}/>}</div>
    {answer?.video_id && <YouTubePreview key={answer.video_id} videoId={answer.video_id}/>}
    {answer?.platform !== "YouTube" && <div className="import-footer"><span>YouTube · Twitch · Kick · TikTok Live · Facebook</span>
      {onUpload ? <button onClick={onUpload} className="text-link"><UploadCloud size={16}/> Subir MP4</button>
        : <Link href={href("crear")} className="text-link"><UploadCloud size={16}/> Subir MP4</Link>}</div>}
  </section>;
}

function Jobs({ jobs, clips, newer, older }: { jobs?: Job[]; clips?: boolean; newer?: () => void; older?: () => void }) {
  return <section className="panel jobs-panel">
    <div className="section-heading jobs-heading"><span className="tile-icon blue"><Activity size={19}/></span>
      <div><h2>{clips ? "Historial de clips" : "Actividad reciente"}</h2><p>{clips ? "Revisa el estado y descarga tus exportaciones." : "Consulta el estado de tus últimos procesamientos."}</p></div>
      {!clips && <Link className="text-link" href={href("clips")}>Ver actividad <ArrowUpRight size={15}/></Link>}</div>
    {!jobs ? <p className="loading-jobs" role="status">Consultando actividad…</p> : jobs.length ? <div className="job-list">{jobs.map(job => <Link href={href("tarea/" + job.id)} className="job-row" key={job.id}>
      <span className="tile-icon slate"><Film size={18}/></span><div><strong>{job.title}</strong><small>{date(job.created_at)} · {job.duration} s · {job.aspect}</small></div>
      <StatusBadge status={job.status}/><ArrowUpRight className="row-arrow" size={16}/>
    </Link>)}</div> : <Empty title="Aún no hay actividad" copy="Cuando subas un MP4, podrás seguir aquí su procesamiento."/>}
    {(newer || older) && <div className="pagination">
      {newer && <Button variant="outline" onClick={newer}>Anteriores</Button>}
      {older && <Button variant="outline" onClick={older}>Más antiguos</Button>}
    </div>}
  </section>;
}

function Dashboard({ stats, jobs }: { stats?: Stats; jobs?: Job[] }) {
  const metrics = [
    { name: "Clips generados", value: stats?.generated, icon: Film, color: "blue", note: "Exportaciones completadas" },
    { name: "En procesamiento", value: stats?.active, icon: Activity, color: "cyan", note: "Subidas y tareas activas" },
    { name: "Clips publicados", value: stats?.published, icon: Send, color: "purple", note: "Publicación aún no habilitada" },
    { name: "Almacenamiento", value: stats ? size(stats.storage_bytes) : undefined, icon: HardDrive, color: "green", note: "Archivos temporales registrados" },
  ];
  return <>
    <section className="hero">
      <div className="hero-copy"><div className="hero-label"><span/> ESPACIO DE TRABAJO</div>
        <h1>Estudio de clips</h1><p>Recorta tus videos y conviértelos en clips listos para compartir.</p>
        <Button asChild><Link href={href("crear")}><Plus size={19}/> Crear clip <ArrowRight size={16}/></Link></Button></div>
      <HeroArt/>
    </section>
    <div className="overview-title"><h2>Resumen de actividad</h2></div>
    <section className="metrics">{metrics.map(({ name, value, icon: Icon, color, note }) => <article className="panel metric" key={name}>
      <div className="metric-top"><span className={`tile-icon ${color}`}><Icon size={18}/></span><span>{name}</span></div>
      <strong>{value ?? "—"}</strong><small>{note}</small>
    </article>)}</section>
    <div className="dashboard-grid"><div><SourceForm/><Jobs jobs={jobs?.slice(0, 5)}/></div>
      <aside className="panel performance"><div className="section-heading"><span className="tile-icon cyan"><Activity size={19}/></span><div><h2>Operación</h2><p>Estado de tu espacio</p></div></div>
        <dl><div><dt><UsersRound size={16}/> Streamers registrados</dt><dd>{stats?.streamers ?? "—"}</dd></div>
          <div><dt><Radio size={16}/> Directos activos</dt><dd>{stats?.live ?? "—"}</dd></div>
          <div><dt><CircleAlert size={16}/> Tareas fallidas</dt><dd>{stats?.failed ?? "—"}</dd></div>
          <div><dt><Clock3 size={16}/> Tiempo medio</dt><dd>{stats?.average_seconds == null ? "—" : `${stats.average_seconds} s`}</dd></div></dl>
        <h3>Publicaciones por plataforma</h3>
        <dl className="platform-list">{platforms.map(({ name, icon: Icon, color }) => <div key={name}><dt><span className={`tile-icon ${color}`}><Icon size={15}/></span>{name}</dt><dd>{stats?.by_platform[name] ?? "—"}</dd></div>)}</dl>
      </aside>
    </div>
  </>;
}

function CreateClip({ session, initialTemplate }: { session: Session; initialTemplate: string }) {
  const router = useRouter();
  const fileInput = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File>();
  const [preview, setPreview] = useState("");
  const [title, setTitle] = useState("");
  const [error, setError] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [mode, setMode] = useState<"manual" | "automatic">("automatic");

  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function choose(value?: File) {
    if (!value || busy) return;
    setError("");
    if (!value.name.toLowerCase().endsWith(".mp4") || !value.size || value.size > session.max_upload_mb * 1024 ** 2) {
      setError(`Selecciona un MP4 de hasta ${session.max_upload_mb} MB.`);
      return;
    }
    setFile(value);
    setTitle(value.name.slice(0, -4).slice(0, 180));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file || !confirmed || busy) return;
    const form = new FormData(event.currentTarget);
    const query = new URLSearchParams({ authorized: "true", mode });
    for (const key of ["title", "duration", "aspect", "resolution", "template"]) query.set(key, String(form.get(key)));
    if (mode === "automatic") {
      query.set("max_clips", String(form.get("max_clips")));
      query.set("min_score", String(form.get("min_score")));
    } else {
      query.set("start", String(form.get("start")));
    }
    setBusy(true);
    setError("");
    try {
      const job = await api<Job>("jobs?" + query, { method: "POST", headers: { ...action, "Content-Type": "video/mp4" }, body: file });
      router.push(href("tarea/" + job.id));
    } catch (error) { setError((error as Error).message); }
    finally { setBusy(false); }
  }

  return <><PageTitle title="Crear clips" copy="Detecta momentos automáticamente o recorta un tramo de tu MP4."/>
    <div className="create-grid"><form className="panel create-panel" onSubmit={submit}>
      <div className="section-heading"><span className="tile-icon blue"><UploadCloud size={19}/></span><div><h2>Archivo de origen</h2><p>MP4 · Hasta {session.max_upload_mb} MB y {session.max_source_seconds} s</p></div></div>
      <input className="sr-only" ref={fileInput} type="file" accept="video/mp4,.mp4" tabIndex={-1} aria-label="Archivo de origen" onChange={event => choose(event.target.files?.[0])}/>
      <button type="button" className={`dropzone ${dragging ? "dragging" : ""}`} disabled={busy}
        onClick={() => fileInput.current?.click()}
        onDragOver={event => { event.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={event => { event.preventDefault(); setDragging(false); choose(event.dataTransfer.files[0]); }}>
        <UploadCloud size={25}/><strong>{file ? file.name : "Selecciona o arrastra un MP4"}</strong><span>{file ? size(file.size) + " · Cambiar archivo" : "Elegir archivo"}</span>
      </button>
      <fieldset disabled={busy}><legend>Configuración del clip</legend>
        <div className="form-grid">
          <label className="wide">Título<input name="title" required maxLength={180} value={title} onChange={event => setTitle(event.target.value)}/></label>
          <label className="wide">Selección de momentos<select value={mode} onChange={event => setMode(event.target.value === "manual" ? "manual" : "automatic")}>
            <option value="automatic">Detectar automáticamente</option><option value="manual">Elegir inicio manualmente</option>
          </select></label>
          {mode === "automatic" ? <>
            <label>Máximo de clips<input name="max_clips" type="number" min="1" max={session.max_auto_clips} defaultValue={Math.min(3, session.max_auto_clips)} required/></label>
            <label>Umbral de selección (1–100)<input name="min_score" type="number" min="1" max="100" defaultValue="55" required/></label>
          </> : <label>Inicio (segundos)<input name="start" type="number" min="0" max={session.max_source_seconds - 1} step="0.1" defaultValue="0" required/></label>}
          <label>Duración<select name="duration" defaultValue="30">{[15, 30, 45, 60].map(value => <option key={value} value={value}>{value} segundos</option>)}</select></label>
          <label>Formato<select name="aspect" defaultValue="9:16"><option value="9:16">9:16 · Vertical</option><option value="16:9">16:9 · Horizontal</option><option value="1:1">1:1 · Cuadrado</option></select></label>
          <label>Resolución<select name="resolution" defaultValue="720"><option value="720">720p</option>{session.max_resolution >= 1080 && <option value="1080">1080p</option>}</select></label>
          <label className="wide">Plantilla<select name="template" defaultValue={initialTemplate === "center" ? "center" : "original"}>{templates.slice(0, 2).map(template => <option key={template.id} value={template.id}>{template.name}</option>)}</select></label>
        </div>
        <label className="checkbox"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)}/> Tengo permiso para procesar este video.</label>
      </fieldset>
      <div aria-live="polite">{error && <Notice text={error}/>}</div>
      <Button disabled={!file || !confirmed || busy}>{busy ? <LoaderCircle className="spin" size={17}/> : <Scissors size={17}/>} {busy ? "Subiendo archivo…" : mode === "automatic" ? "Detectar y generar clips" : "Generar clip"}</Button>
    </form><div className="stack"><SourceForm onUpload={() => fileInput.current?.click()}/>
      {file && preview && <section className="panel preview"><h2>Vista previa del video de origen</h2><video controls playsInline preload="metadata" src={preview}/></section>}</div></div></>;
}

function PageTitle({ title, copy }: { title: string; copy: string }) {
  return <div className="page-title"><h1>{title}</h1><p>{copy}</p></div>;
}

function AutomaticStories({ enabled }: { enabled: boolean }) {
  const [job, setJob] = useState<Job>();
  const [media, setMedia] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    if (!enabled) return;
    let active = true;
    let timer: number;
    async function load(id?: string) {
      try {
        const latest = id
          ? await api<Job>(`jobs/${id}`)
          : await api<Job>("stories/today", json({}));
        if (!active) return;
        setJob(latest);
        setError("");
        if (latest.status === "ready" && !latest.deleted_at) {
          const result = await api<{ url: string }>(`jobs/${latest.id}/media`);
          if (active) setMedia(result.url);
        } else if (latest.status !== "ready" && latest.status !== "failed") {
          timer = window.setTimeout(() => load(latest.id), 2500);
        }
      } catch (failure) {
        if (!active) return;
        setError((failure as Error).message);
        if (!(failure instanceof ApiError) || failure.status === 429 || failure.status >= 500) {
          timer = window.setTimeout(() => load(id), 8000);
        }
      }
    }
    load();
    return () => { active = false; window.clearTimeout(timer); };
  }, [enabled]);

  async function download() {
    if (!job) return;
    try {
      const result = await api<{ url: string }>(`jobs/${job.id}/media?download=true`);
      window.location.assign(result.url);
    } catch (failure) { setError((failure as Error).message); }
  }

  const preparing = job?.status === "queued" || job?.status === "validating" || job?.status === "analyzing";
  return <>
    <PageTitle title="Videos automáticos" copy="Una historia nueva al día, elegida y narrada por ClipFlow."/>
    <section className="panel story-view">
      {!enabled && <Notice text="El generador de historias necesita configurar la voz del worker."/>}
      {enabled && !job && !error && <p role="status">Buscando un tema…</p>}
      {error && <Notice text={error}/>}
      {job && <>
        <h2>{job.title}</h2>
        {job.status === "failed" && <Notice text={job.error ?? "No se pudo generar la historia."}/>}
        {preparing && <p role="status">Buscando y preparando la historia…</p>}
        {(job.status === "rendering" || job.status === "saving") && <p role="status">Creando voz, subtítulos y escenas…</p>}
        {job.deleted_at && <Notice text="Este video ha caducado."/>}
        {media && <>
          <video src={media} aria-label={job.title} autoPlay controls playsInline preload="metadata"/>
          <Button variant="outline" onClick={download}><ArrowDownToLine size={17}/> Descargar video</Button>
        </>}
        {job.story_source && <p>Texto adaptado de <a className="text-link" href={job.story_source}
          target="_blank" rel="noopener noreferrer">Wikipedia</a> · <a className="text-link"
          href="https://creativecommons.org/licenses/by-sa/4.0/deed.es"
          target="_blank" rel="noopener noreferrer">CC BY-SA 4.0</a></p>}
      </>}
    </section>
  </>;
}

function JobDetails({ id }: { id: string }) {
  const [job, setJob] = useState<Job>();
  const [error, setError] = useState("");
  const [media, setMedia] = useState("");
  const [mediaError, setMediaError] = useState("");
  useEffect(() => {
    let active = true;
    let timer: number;
    async function load() {
      try {
        const result = await api<Job>("jobs/" + encodeURIComponent(id));
        if (!active) return;
        setJob(result);
        setError("");
        if (!["ready", "failed", "no_matches"].includes(result.status)) timer = window.setTimeout(load, 3000);
      } catch (error) {
        if (active) {
          setError((error as Error).message);
          if (!(error instanceof ApiError) || error.status >= 500) timer = window.setTimeout(load, 5000);
        }
      }
    }
    load();
    return () => { active = false; window.clearTimeout(timer); };
  }, [id]);

  async function getMedia(download: boolean, clip = 1) {
    setMediaError("");
    try {
      const result = await api<{ url: string }>(`jobs/${id}/media?download=${download}&clip=${clip}`);
      if (download) window.location.assign(result.url);
      else setMedia(result.url);
    } catch (error) { setMediaError((error as Error).message); }
  }
  const automatic = job?.mode === "automatic";
  const stages: Status[] = ["uploading", "queued", "validating"];
  if (automatic) stages.push("analyzing");
  stages.push("rendering", "saving", "ready");
  const currentStage = job?.status === "no_matches" ? "analyzing" : job?.status;
  const reached = currentStage ? stages.indexOf(currentStage) : -1;
  return <><Link href={href("clips")} className="text-link back"><ArrowLeft size={16}/> Mis clips</Link>
    <PageTitle title={job?.title ?? "Progreso del clip"} copy="Seguimiento por etapas del procesamiento."/>
    {error && <Notice text={error}/>}
    {!job && !error && <p role="status">Consultando tarea…</p>}
    {job && <div className="create-grid"><section className="panel detail"><StatusBadge status={job.status}/>
      <dl>{automatic ? <div><dt>Clips generados</dt><dd>{job.clips.length}</dd></div>
        : <div><dt>Inicio del fragmento</dt><dd>{job.start} s</dd></div>}
        <div><dt>Duración por clip</dt><dd>{job.duration} s</dd></div>
        <div><dt>Formato</dt><dd>{job.aspect} · {job.resolution}p</dd></div><div><dt>Creado</dt><dd>{date(job.created_at)}</dd></div></dl>
      {job.error && <Notice text={job.error}/>}
      {job.status === "no_matches" && <Notice text={`Ningún tramo alcanzó el umbral de ${job.min_score}/100. Puedes probar otro video o ajustar el umbral.`}/>}
      {job.status === "ready" && (job.deleted_at ? <Notice text="El MP4 temporal ha caducado. El historial sigue disponible."/>
        : <>{automatic ? <ol className="highlight-results">{job.clips.map(clip => <li key={clip.number}>
            <h3>Clip {clip.number}</h3>
            <p>{clip.start}–{clip.start + job.duration} s · Puntuación estimada {clip.score}/100</p>
            <div className="detail-actions">
              <Button onClick={() => getMedia(true, clip.number)}><ArrowDownToLine size={17}/> Descargar MP4</Button>
              <Button variant="outline" onClick={() => getMedia(false, clip.number)}>Reproducir</Button>
            </div>
          </li>)}</ol> : <div className="detail-actions">
          <Button onClick={() => getMedia(true)}><ArrowDownToLine size={17}/> Descargar MP4</Button>
          <Button variant="outline" onClick={() => getMedia(false)}>Reproducir</Button></div>}
          {mediaError && <Notice text={mediaError}/>}
          {media && <video src={media} controls playsInline preload="metadata"/>}</>)}
    </section><section className="panel detail"><h2>Etapas</h2><ol className="stages">{stages.map((stage, index) =>
      <li key={stage} className={index <= reached ? "reached" : ""}><i/>{states[stage]}</li>)}</ol></section></div>}
  </>;
}

const pendingInfo: Record<string, { title: string; copy: string; empty: string; detail: string }> = {
  directos: { title: "Directos en vivo", copy: "Fuentes y estado de las transmisiones.", empty: "Captura en directo pendiente", detail: "La detección del estado y la captura dependen del acceso autorizado de cada plataforma." },
  streamers: { title: "Streamers monitoreados", copy: "Canales para seguimiento automático.", empty: "Monitoreo pendiente", detail: "El registro y el seguimiento continuo se habilitarán con los conectores oficiales." },
  publicaciones: { title: "Publicaciones", copy: "Seguimiento de clips enviados a redes sociales.", empty: "Cola aún no habilitada", detail: "Los clips exportados se pueden descargar desde Mis clips." },
  automatizaciones: { title: "Automatizaciones", copy: "Reglas de generación, aprobación y publicación.", empty: "Publicación automática desactivada", detail: "La edición de reglas y la programación estarán disponibles con la cola de publicaciones." },
};

function Templates() {
  return <><PageTitle title="Plantillas" copy="Selecciona cómo encuadrar tu video en el formato de salida."/>
    <div className="template-grid">{templates.map((template, index) => <article key={template.id} className="panel template">
      <div className={`template-art template-${template.id}`}><span><i/><i/><i/></span></div>
      <div><h2>{template.name}</h2><p>{template.copy}</p>
        {index < 2 ? <Button asChild variant="outline"><Link href={href("crear/" + template.id)}>Usar plantilla <ArrowRight size={15}/></Link></Button>
          : <span className="muted-badge">Pendiente</span>}</div>
    </article>)}</div></>;
}

function Integrations() {
  return <><PageTitle title="Integraciones" copy="Destinos de publicación de ClipFlow AI."/>
    <div className="integration-grid">{platforms.map(({ name, icon: Icon, copy, color }) => <article className="panel integration" key={name}>
      <span className={`tile-icon ${color}`}><Icon size={22}/></span><h2>{name}</h2><p>{copy}</p>
      <span className="muted-badge">Desconectado</span>
      <dl><div><dt>Cuenta vinculada</dt><dd>—</dd></div><div><dt>Permisos</dt><dd>—</dd></div><div><dt>Fecha de conexión</dt><dd>—</dd></div><div><dt>Token</dt><dd>—</dd></div></dl>
      <p>Conexión OAuth pendiente de implementación.</p>
    </article>)}</div></>;
}

export default function Studio() {
  const path = usePathname();
  const current = path.split("/")[2] ?? "";
  const parameter = path.split("/")[3] ?? "";
  const [session, setSession] = useState<Session>();
  const [authState, setAuthState] = useState<"loading" | "locked" | "open" | "error">("loading");
  const [authError, setAuthError] = useState("");
  const [busy, setBusy] = useState(false);
  const [menu, setMenu] = useState(false);
  const [jobs, setJobs] = useState<Job[]>();
  const [stats, setStats] = useState<Stats>();
  const [dataError, setDataError] = useState("");
  const [offset, setOffset] = useState(0);
  const [more, setMore] = useState(false);

  const loadSession = useCallback(async () => {
    setAuthError("");
    try {
      setSession(await api<Session>("session"));
      setAuthState("open");
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) setAuthState("locked");
      else { setAuthError((error as Error).message); setAuthState("error"); }
    }
  }, []);
  useEffect(() => { loadSession(); }, [loadSession]);

  useEffect(() => {
    if (authState !== "open" || (current !== "" && current !== "clips")) return;
    let active = true;
    const update = async () => {
      try {
        const page = await api<Job[]>(`jobs?limit=26&offset=${current ? offset : 0}`);
        const freshStats = current ? undefined : await api<Stats>("stats");
        if (!active) return;
        setJobs(page.slice(0, 25));
        setMore(page.length > 25);
        if (freshStats) setStats(freshStats);
        setDataError("");
      } catch (error) {
        if (!active) return;
        if (error instanceof ApiError && error.status === 401) setAuthState("locked");
        else setDataError((error as Error).message);
      }
    };
    update();
    const timer = window.setInterval(update, 5000);
    return () => { active = false; window.clearInterval(timer); };
  }, [authState, current, offset]);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setAuthError("");
    try {
      await api("login", json({ password: new FormData(event.currentTarget).get("password") }));
      await loadSession();
    } catch (error) { setAuthError((error as Error).message); }
    finally { setBusy(false); }
  }

  async function logout() {
    try {
      await api("logout", { method: "POST", headers: action });
      setSession(undefined); setJobs(undefined); setStats(undefined); setAuthState("locked");
    } catch (error) { setDataError((error as Error).message); }
  }

  if (authState !== "open" || !session) return <div className="login-shell"><div className="panel login">
    <Logo/><h1>Acceso al estudio</h1>
    {authState === "loading" && <p role="status">Comprobando sesión…</p>}
    {authState === "locked" && <form onSubmit={login}><label>Contraseña de administrador<input name="password" type="password" autoComplete="current-password" required maxLength={256}/></label>
      <Button disabled={busy}>{busy ? "Verificando…" : "Entrar al estudio"} <ArrowRight size={17}/></Button></form>}
    {authError && <Notice text={authError}/>}
    {authState === "error" && <Button onClick={loadSession}>Reintentar</Button>}
  </div></div>;

  const match = navigation.find(item => item.path === current);
  const pending = pendingInfo[current];
  return <div className="workspace">
    {menu && <button className="overlay" aria-label="Cerrar navegación" onClick={() => setMenu(false)}/>}
    <aside id="studio-navigation" className={`sidebar ${menu ? "sidebar-open" : ""}`}>
      <Logo/><button className="mobile close-menu" aria-label="Cerrar menú" onClick={() => setMenu(false)}><X size={22}/></button>
      <nav aria-label="Navegación principal"><small>ESPACIO DE TRABAJO</small>
        {navigation.map(({ label, path, icon: Icon }) => <div key={path}>
          {path === "integraciones" && <small className="nav-group">GESTIÓN</small>}
          <Link aria-current={current === path ? "page" : undefined} className={`nav-link ${current === path ? "selected" : ""}`}
            href={href(path)} onClick={() => { setMenu(false); setOffset(0); }}><Icon size={17}/>{label}</Link>
        </div>)}
      </nav>
      <div className="sidebar-footer"><span className="avatar">CF</span><div><strong>Administrador</strong><small>Espacio privado</small></div>
        <button aria-label="Cerrar sesión" title="Cerrar sesión" onClick={logout}><LogOut size={17}/></button></div>
    </aside>
    <div className="main">
      <header className="topbar"><div><button className="mobile" aria-label="Abrir menú" aria-expanded={menu} aria-controls="studio-navigation" onClick={() => setMenu(!menu)}><Menu size={22}/></button>
        <span className="breadcrumb">Estudio <span>/</span> <strong>{match?.label ?? "Tarea"}</strong></span></div>
        <Button asChild><Link href={href("crear")}><Plus size={17}/> Nuevo clip</Link></Button>
      </header>
      <main className="content">
        {dataError && <Notice text={dataError}/>}
        {current === "" && <Dashboard stats={stats} jobs={jobs}/>}
        {current === "crear" && <CreateClip key={parameter} session={session} initialTemplate={parameter}/>}
        {current === "historias" && <AutomaticStories enabled={session.stories_enabled}/>}
        {current === "clips" && <><PageTitle title="Mis clips" copy="Accede a tus tareas y exportaciones."/><Jobs jobs={jobs} clips
          newer={offset > 0 ? () => setOffset(offset - 25) : undefined} older={more ? () => setOffset(offset + 25) : undefined}/></>}
        {current === "tarea" && <JobDetails key={parameter} id={parameter}/>}
        {current === "plantillas" && <Templates/>}
        {current === "integraciones" && <Integrations/>}
        {current === "editor" && <><PageTitle title="Editor de video" copy="Define el inicio, la duración y el encuadre desde el formulario de creación."/>
          <Button asChild><Link href={href("crear")}><SlidersHorizontal size={17}/> Abrir recorte manual</Link></Button></>}
        {current === "configuracion" && <><PageTitle title="Configuración" copy="Límites efectivos de esta instalación."/>
          <section className="panel detail"><dl><div><dt>Tamaño máximo</dt><dd>{session.max_upload_mb} MB</dd></div>
          <div><dt>Duración máxima del origen</dt><dd>{session.max_source_seconds} s</dd></div><div><dt>Resolución máxima</dt><dd>{session.max_resolution}p</dd></div></dl>
          <Button variant="outline" onClick={logout}><LogOut size={17}/> Cerrar sesión</Button></section></>}
        {pending && <><PageTitle title={pending.title} copy={pending.copy}/><section className="panel"><Empty title={pending.empty} copy={pending.detail}/></section>{current === "directos" && <SourceForm/>}</>}
        {!match && current !== "tarea" && <PageTitle title="Página no disponible" copy="Usa el menú para volver al estudio."/>}
      </main>
    </div>
  </div>;
}
