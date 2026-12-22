// Service Worker - Empregos Lavras & SJDR
// Troque o número da versão sempre que quiser forçar a atualização do cache.
const CACHE = 'vagas-mg-v8';
const ARQUIVOS = [
  './',
  './index.html',
  './manifest.json',
  './vagas.json',
  './icon-192.png',
  './icon-512.png'
];

self.addEventListener('install', (event) => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE).then((cache) =>
      // Adiciona um por um: se um arquivo faltar, os outros continuam sendo salvos.
      Promise.all(ARQUIVOS.map((url) => cache.add(url).catch(() => null)))
    )
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((chaves) =>
        Promise.all(chaves.filter((k) => k !== CACHE).map((k) => caches.delete(k)))
      )
      .then(() => self.clients.claim())
  );
});

// Rede primeiro: sempre tenta a versão mais nova e só usa o cache se estiver offline.
self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  if (new URL(req.url).origin !== self.location.origin) return;

  event.respondWith(
    fetch(req)
      .then((resp) => {
        if (resp && resp.ok) {
          const copia = resp.clone();
          caches.open(CACHE).then((cache) => cache.put(req, copia));
        }
        return resp;
      })
      .catch(() =>
        caches.match(req).then(
          (hit) => hit || (req.mode === 'navigate' ? caches.match('./index.html') : undefined)
        )
      )
  );
});
