self.addEventListener('fetch',event=>{
  const url=new URL(event.request.url)
  if(event.request.method!=='GET'||url.origin!==location.origin||!url.pathname.startsWith('/assets/'))return
  event.respondWith((async()=>{
    const cache=await caches.open('avr-static-v2')
    const hit=await cache.match(event.request)
    if(hit)return hit
    const response=await fetch(event.request)
    if(response.ok){
      await cache.put(event.request,response.clone())
      const keys=await cache.keys()
      if(keys.length>32)await cache.delete(keys[0])
    }
    return response
  })())
})
