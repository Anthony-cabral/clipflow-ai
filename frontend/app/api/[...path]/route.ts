export const runtime = "nodejs";
export const dynamic = "force-dynamic";

async function proxy(request: Request, context: { params: Promise<{ path: string[] }> }) {
  const base = process.env.API_INTERNAL_URL;
  if (!base) {
    return Response.json({ detail: "Falta configurar la URL de la API." }, { status: 503 });
  }
  const { path } = await context.params;
  if (path.some(segment => !/^[a-zA-Z0-9-]+$/.test(segment))) {
    return Response.json({ detail: "Ruta desconocida." }, { status: 404 });
  }
  const target = new URL("/api/" + path.join("/"), base.includes("://") ? base : "http://" + base);
  target.search = new URL(request.url).search;
  const headers = new Headers();
  for (const name of ["cookie", "content-type", "content-length", "x-clipflow-action", "range"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body: request.method === "POST" ? request.body : undefined,
      duplex: "half",
      cache: "no-store",
      redirect: "manual",
    } as RequestInit & { duplex: "half" });
    const result = new Headers({ "cache-control": "no-store" });
    for (const name of ["content-type", "content-range", "accept-ranges", "content-disposition"]) {
      const value = upstream.headers.get(name);
      if (value) result.set(name, value);
    }
    if (!upstream.headers.has("content-encoding")) {
      const length = upstream.headers.get("content-length");
      if (length) result.set("content-length", length);
    }
    for (const cookie of upstream.headers.getSetCookie()) result.append("set-cookie", cookie);
    return new Response(upstream.body, { status: upstream.status, headers: result });
  } catch {
    return Response.json({ detail: "No se pudo contactar con la API." }, { status: 502 });
  }
}

export const GET = proxy;
export const POST = proxy;
