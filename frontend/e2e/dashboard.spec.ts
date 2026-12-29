import {test, expect} from '@playwright/test'
for (const width of [360,1280]) {
  test('Separate controls '+width,async({page})=>{
    const errors:string[]=[]
    page.on('pageerror', e=>errors.push(e.message))
    await page.setViewportSize({width,height:width===360?720:850})
    await page.goto('/')
    await expect(page.getByText('Input Source',{exact:true}).first()).toBeVisible()
    await page.getByText('Customize inputs',{exact:true}).first().click()
    await expect(page.getByPlaceholder('Game Console').first()).toBeVisible()
    await page.getByText('Android TV',{exact:true}).filter({visible:true}).last().click()
    await expect(page.getByLabel('Control transport')).toBeVisible()
    await expect(page.getByText('Input Source',{exact:true})).toHaveCount(0)
    await page.getByText('TV profiles & diagnostics').click()
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    expect(errors).toEqual([])
  })
}


test('ADB fallback while the receiver is discovering',async({page})=>{
  const sent:unknown[]=[]
  await page.setViewportSize({width:375,height:812})
  await page.addInitScript(()=>localStorage.startTab='androidtv')
  await page.routeWebSocket('**/api/v1/ws',ws=>{
    ws.send(JSON.stringify({connected:false,discovering:true,android_tv:{host:'192.168.1.120',connected:false},android_adb:{host:'192.168.1.120',connected:true,authorized:true,enabled:true}}))
  })
  await page.route('**/api/v1/**',r=>{
    if(r.request().method()==='POST')sent.push([new URL(r.request().url()).pathname,r.request().postDataJSON()])
    return r.fulfill({json:{ok:true,role:'admin'}})
  })
  await page.goto('/')
  await expect(page.getByText('ADB online')).toBeVisible()
  await page.getByLabel('Right',{exact:true}).first().click()
  await expect.poll(()=>sent).toEqual([['/api/v1/androidtv/key',{key:'DPAD_RIGHT',mode:'auto',target:'192.168.1.120'}]])
})

test('Czech navigation and independent TV controls',async({page})=>{
  await page.setViewportSize({width:360,height:720})
  await page.addInitScript(()=>localStorage.language='cs')
  await page.goto('/')
  await expect(page.getByText('Zdroj signálu',{exact:true}).first()).toBeVisible()
  await page.getByText('Android TV',{exact:true}).filter({visible:true}).last().click()
  await expect(page.getByText('Profily TV a diagnostika')).toBeVisible()
  await expect(page.getByLabel('Způsob ovládání')).toBeVisible()
  await expect(page.getByRole('button',{name:'Prohledat síť'})).toBeVisible()
  await expect(page.getByText('Zdroj signálu')).toHaveCount(0)
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
})

test('TV selection pins command to tab profile and IP',async({page})=>{
  const sent:string[]=[]
  await page.addInitScript(()=>localStorage.startTab='androidtv')
  await page.routeWebSocket('**/api/v1/ws',ws=>{
    const room=(host:string)=>({name:host,android_tv:{host,connected:true},android_adb:{host,connected:false,enabled:false}})
    ws.send(JSON.stringify({connected:false,tv_profiles:{default:room('192.168.1.1'),second:room('192.168.1.2')}}))
  })
  await page.route('**/api/v1/**',r=>{
    const request=r.request()
    if(request.url().endsWith('/key'))sent.push(request.headers()['x-tv-profile']+' '+request.postDataJSON().target)
    return r.fulfill({json:{ok:true,role:'admin'}})
  })
  await page.goto('/')
  await page.getByLabel('TV profile',{exact:true}).selectOption('second')
  await page.getByLabel('Right',{exact:true}).first().click()
  await expect.poll(()=>sent).toEqual(['second 192.168.1.2'])
})

test('H.264 decoding and screenshot fallback on interrupted video',async({page})=>{
  test.skip(!process.env.PREVIEW_FIXTURE,'Requires generated H.264 test pattern')
  const fixture=await import('node:fs').then(fs=>fs.readFileSync(process.env.PREVIEW_FIXTURE!))
  const host='192.168.1.120'
  const adb={host,connected:true,authorized:true,enabled:true}
  await page.setViewportSize({width:1280,height:850})
  await page.addInitScript(()=>localStorage.startTab='androidtv')
  await page.routeWebSocket('**/api/v1/ws',ws=>{
    ws.send(JSON.stringify({connected:false,android_tv:{host,connected:false},android_adb:adb}))
  })
  let screenshots=0
  await page.route('**/api/v1/**',r=>{
    const url=new URL(r.request().url())
    if(url.pathname.endsWith('/screenshot'))screenshots++
    if(url.pathname.endsWith('/video'))return r.fulfill({body:fixture,contentType:'video/h264'})
    return r.fulfill({json:url.pathname.endsWith('/adb/status')?adb:{role:'admin',ok:true,apps:[]}})
  })
  await page.addInitScript(()=>{
    const request=window.fetch
    window.fetch=async(...args)=>{
      const response=await request(...args)
      if(!String(args[0]).includes('/adb/video?'))return response
      const data=new Uint8Array(await response.arrayBuffer())
      let offset=0
      let first=20000
      while(first<data.length-4 && !(data[first]===0&&data[first+1]===0&&data[first+2]===0&&data[first+3]===1)) first++
      return new Response(new ReadableStream({
        async pull(controller){
          // A static Android launcher can send a short burst and then go idle.
          await new Promise(resolve=>setTimeout(resolve,offset===first?1400:70))
          if(offset>=data.length){controller.close();return}
          const size=offset===0?first:20000
          controller.enqueue(data.slice(offset,offset+size))
          offset+=size
        }
      }))
    }
  })
  await page.goto('/')
  await page.getByLabel('Video resolution').selectOption('360')
  await page.getByText('H.264 preview · 2 min').click()
  await expect.poll(()=>page.locator('video').evaluateAll(nodes=>nodes.some(v=>(v as HTMLVideoElement).videoWidth===640&&(v as HTMLVideoElement).currentTime>0))).toBe(true)
  await expect.poll(()=>page.locator('video').evaluateAll(nodes=>nodes.some(v=>(v as HTMLVideoElement).currentTime>0.3))).toBe(true)
  await expect.poll(()=>screenshots).toBeGreaterThan(0)
  await expect(page.getByText('Video interrupted. Loading screenshot.')).toBeVisible()
})

test('Compact remote fits 360 by 640 with 48px keys',async({page})=>{
  await page.setViewportSize({width:360,height:640})
  await page.addInitScript(()=>localStorage.startTab='androidtv')
  await page.routeWebSocket('**/api/v1/ws',ws=>ws.send(JSON.stringify({
    connected:false,android_tv:{host:'192.168.10.2',connected:true},android_adb:{enabled:false}
  })))
  await page.goto('/')
  await page.getByText('Compact remote',{exact:true}).click()
  const remote=page.locator('.compact-tv')
  await expect(remote).toBeVisible()
  await expect.poll(()=>remote.evaluate(node=>node.scrollHeight)).toBeLessThanOrEqual(640)
  for(const name of ['Up','Down','Left','Right','OK','Home','Menu','Back','Play/Pause','Volume up','Volume down']){
    const box=await remote.getByLabel(name,{exact:true}).boundingBox()
    expect(box?.width,name).toBeGreaterThanOrEqual(48)
    expect(box?.height,name).toBeGreaterThanOrEqual(48)
    expect(box!.y+box!.height,name).toBeLessThanOrEqual(640)
  }
  await page.getByText('Close',{exact:true}).click()
  await expect(remote).toHaveCount(0)
})

test('Slow initial key cannot overlap a repeat or restart after release',async({page})=>{
  const host='192.168.1.121'
  await page.addInitScript(()=>localStorage.startTab='androidtv')
  await page.routeWebSocket('**/api/v1/ws',ws=>ws.send(JSON.stringify({
    connected:false,android_tv:{host,connected:true},android_adb:{enabled:false}
  })))
  let sent=0
  let release!:()=>void
  const gate=new Promise<void>(resolve=>{release=resolve})
  await page.route('**/api/v1/**',async r=>{
    if(r.request().url().endsWith('/key')){
      sent++
      await gate
    }
    await r.fulfill({json:{ok:true,role:'admin'}})
  })
  await page.goto('/')
  const right=page.getByLabel('Right',{exact:true}).first()
  await right.hover()
  await page.mouse.down()
  await expect.poll(()=>sent).toBe(1)
  await page.waitForTimeout(500)
  expect(sent).toBe(1)
  await page.mouse.up()
  release()
  await page.waitForTimeout(450)
  expect(sent).toBe(1)
  await right.hover()
  await page.mouse.down()
  await expect.poll(()=>sent).toBeGreaterThan(2)
  await page.mouse.up()
  const end=sent
  await page.waitForTimeout(450)
  expect(sent).toBe(end)
})


test('Only selected fast ADB transport prewarms without sending a key',async({page})=>{
  const host='192.168.1.121'
  await page.addInitScript(()=>localStorage.startTab='androidtv')
  await page.routeWebSocket('**/api/v1/ws',ws=>ws.send(JSON.stringify({
    connected:false,android_tv:{host,connected:true},android_adb:{host,enabled:true,authorized:true,connected:true,fast_keys:true}
  })))
  const posts:unknown[]=[]
  await page.route('**/api/v1/**',r=>{
    const req=r.request()
    if(req.method()==='POST')posts.push([new URL(req.url()).pathname,req.postDataJSON()])
    return r.fulfill({json:{ok:true,role:'admin',host,enabled:true,authorized:true,connected:true,apps:[]}})
  })
  await page.goto('/')
  const select=page.getByLabel('Control transport')
  await expect(select).toHaveValue('auto')
  expect(posts).toEqual([])
  await select.selectOption('adb')
  await expect.poll(()=>posts).toEqual([['/api/v1/androidtv/prepare-keys',{target:host,mode:'adb'}]])
})


test('Main input order survives reload without changing zone 2',async({page})=>{
  await page.setViewportSize({width:360,height:720})
  await page.goto('/')
  async function settings(){
    await page.getByText('Customize inputs',{exact:true}).first().click()
    return page.locator('button[aria-label^="Move down "]')
  }
  const buttons=await settings()
  const first=await buttons.first().getAttribute('aria-label')
  const second=await buttons.nth(1).getAttribute('aria-label')
  expect(first).not.toEqual(second)
  await buttons.first().click()
  await expect(buttons.first()).toHaveAttribute('aria-label',second!)
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  await page.reload()
  const restored=await settings()
  await expect(restored.first()).toHaveAttribute('aria-label',second!)
  expect(await page.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('inputs:')&&k.endsWith(':zone2')))).toEqual([])
})
