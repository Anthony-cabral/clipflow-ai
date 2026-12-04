"use client";

import { type FormEvent, useState } from "react";
import { ArrowUpRight, Play } from "lucide-react";
import { Button } from "./ui/button";

export function YouTubePreview({ videoId }: { videoId: string }) {
  const [range, setRange] = useState<{ start: number; end: number }>();
  const [revision, setRevision] = useState(0);
  const params = new URLSearchParams({ playsinline: "1", hl: "es" });
  if (range) {
    if (range.start > 0) params.set("start", String(range.start));
    params.set("end", String(range.end));
    params.set("autoplay", "1");
  }

  function playRange(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const start = Number(form.get("start"));
    const duration = Number(form.get("duration"));
    setRange({ start, end: start + duration });
    setRevision(value => value + 1);
  }

  return <div className="youtube-preview">
    <iframe
      key={revision}
      title="Reproductor de YouTube"
      src={`https://www.youtube-nocookie.com/embed/${encodeURIComponent(videoId)}?${params}`}
      referrerPolicy="strict-origin"
      allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
      allowFullScreen
    />
    <form className="youtube-range" onSubmit={playRange}>
      <div className="form-grid">
        <label>Inicio (segundos)<input name="start" type="number" min={0} max={86400} step={1} defaultValue={0} required/></label>
        <label>Duración<select name="duration" defaultValue={30}>
          {[15, 30, 45, 60].map(seconds => <option key={seconds} value={seconds}>{seconds} segundos</option>)}
        </select></label>
      </div>
      <div className="detail-actions">
        <Button type="submit" variant="outline"><Play size={15}/> Ver fragmento</Button>
        {range && <Button type="button" variant="ghost" onClick={() => setRange(undefined)}>Volver al video</Button>}
      </div>
    </form>
    <p role="status">{range ? `Tramo seleccionado de ${range.start} a ${range.end} s. ` : ""}
      Vista por tiempo en YouTube. En directos depende de que el reproductor permita retroceder.</p>
    <a className="text-link" href={`https://www.youtube.com/watch?v=${encodeURIComponent(videoId)}`}
      target="_blank" rel="noopener noreferrer">Abrir en YouTube <ArrowUpRight size={15}/></a>
  </div>;
}
