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
