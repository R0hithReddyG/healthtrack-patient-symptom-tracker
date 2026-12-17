import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname } from "node:path";

const MAX_BODY = 100_000;
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml" };
const HEADERS = {
  "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
  "Referrer-Policy": "no-referrer", // share links hold a secret token in the address
  "X-Content-Type-Options": "nosniff",
};

export class HttpError extends Error {
  constructor(status, message, details) {
    super(message);
    Object.assign(this, { status, details });
  }
}

export const invalidRequest = (details) => new HttpError(400, "Invalid request.", details);

async function readJson(req) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size <= MAX_BODY) chunks.push(chunk);
  }
  if (size > MAX_BODY) throw new HttpError(413, "That request is too large.");
  let body;
  try {
    body = JSON.parse(Buffer.concat(chunks).toString());
  } catch {
    throw invalidRequest({ body: "The body must be valid JSON." });
  }
  if (body === null || typeof body !== "object" || Array.isArray(body)) throw invalidRequest({ body: "The body must be a JSON object." });
  return body;
}

function decode(text) {
  try {
    return decodeURIComponent(text);
  } catch {
    throw new HttpError(400, "That address isn't valid.");
  }
}

/**
 * routes: [method, /^path$/, handler], where handler gets { params, query, token, json } and returns [status, body].
 * files: { "/address": "file in web/" }. Only files listed here can be downloaded.
 * allowRequest: optional check that can throw an HttpError before anything else runs.
 */
export function serve(routes, files, allowRequest) {
  return createServer(async (req, res) => {
    const send = (status, type, body, headers) => {
      res.writeHead(status, { "Content-Type": type, ...HEADERS, ...headers });
      res.end(body);
    };
    const sendJson = (status, body, headers) => send(status, "application/json", JSON.stringify(body), { "Cache-Control": "no-store", ...headers });
    try {
      allowRequest?.(req);
      const [path, search] = req.url.split("?", 2);
      const method = req.method === "HEAD" ? "GET" : req.method;
      if (method === "GET" && Object.hasOwn(files, path)) {
        const content = await readFile(new URL(`web/${files[path]}`, import.meta.url));
        return send(200, TYPES[extname(files[path])], content, { "Cache-Control": "no-cache" });
      }
      const matches = routes.filter(([, pattern]) => pattern.test(path));
      const route = matches.find(([routeMethod]) => routeMethod === method);
      if (!route) throw matches.length ? new HttpError(405, "Method not allowed.") : new HttpError(404, "Not found.");
      const [status, body] = await route[2]({
        params: path.match(route[1]).slice(1).map(decode),
        query: new URLSearchParams(search),
        token: req.headers.authorization?.match(/^Bearer (\S+)$/i)?.[1],
        json: () => readJson(req),
      });
      sendJson(status, body);
    } catch (error) {
      if (error instanceof HttpError) {
        const headers = error.status === 401 ? { "WWW-Authenticate": "Bearer" } : {};
        return sendJson(error.status, { error: error.message, details: error.details }, headers);
      }
      console.error(error);
      sendJson(500, { error: "Something went wrong on the server." });
    }
  });
}
