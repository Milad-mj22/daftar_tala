self.addEventListener("install", (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.mode !== "navigate" || request.method !== "GET" || new URL(request.url).origin !== self.location.origin) {
    return;
  }
  event.respondWith(fetch(request).catch(() => new Response(`<!doctype html>
    <html lang="fa" dir="rtl">
      <meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <title>{{ app_name|escapejs }} | قطع ارتباط</title>
      <style>
        body{padding:1.5rem;background:#f5f6f2;color:#142622;font-family:Tahoma,sans-serif}
        main{max-width:29rem;margin:10vh auto;background:white;padding:1.5rem;border-radius:1rem}
        a{color:#2b654c;font-weight:bold}
      </style>
      <main>
        <h1>ارتباط با {{ app_name|escapejs }} قطع شده است</h1>
        <p>پس از وصل شدن به شبکه، دوباره صفحه را باز کنید.</p>
        <a href="{{ start_url|escapejs }}">باز کردن برنامه</a>
      </main>
    </html>`, {status: 503, headers: {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}})));
});
