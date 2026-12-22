// Run the Worker on this computer with an in-memory KV, for trying the page
// before it goes to Cloudflare:  PP_TOKEN=<24+ chars> PP_PORT=8787 node test/serve.mjs
// Nothing is kept: stopping it forgets every page.
import http from 'node:http'
import worker from '../worker.js'

// Like Cloudflare's KV: a value, and the small metadata a listing returns
// with each key (the families' files are listed without being read, أ-٨).
const store = new Map(), meta = new Map()
const CERTS = {
  async get(k) { const v = store.get(k); return v === undefined ? null : v },
  async put(k, v, o = {}) { store.set(k, String(v)); if (o.metadata) meta.set(k, o.metadata); else meta.delete(k) },
  async delete(k) { store.delete(k); meta.delete(k) },
  async list({ prefix = '' } = {}) { return { keys: [...store.keys()].filter(k => k.startsWith(prefix)).map(name => (meta.has(name) ? { name, metadata: meta.get(name) } : { name })), list_complete: true } },
}
const env = { CERTS, UPLOAD_TOKEN: process.env.PP_TOKEN || '' }
const port = Number(process.env.PP_PORT || 8787)

http.createServer(async (req, res) => {
  const chunks = []
  for await (const c of req) chunks.push(c)
  const body = chunks.length ? Buffer.concat(chunks) : undefined
  const r = await worker.fetch(new Request('http://127.0.0.1:' + port + req.url, { method: req.method, headers: req.headers, body }), env)
  res.writeHead(r.status, Object.fromEntries(r.headers))
  res.end(Buffer.from(await r.arrayBuffer()))
}).listen(port, '127.0.0.1', () => console.log('READY http://127.0.0.1:' + port))
