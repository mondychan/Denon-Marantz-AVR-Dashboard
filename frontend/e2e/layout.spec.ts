import {test, expect} from '@playwright/test'

test('TV artwork, custom remote and default recovery at 360px',async({page})=>{
  const sent:string[]=[]
  await page.setViewportSize({width:360,height:640})
  await page.addInitScript(()=>localStorage.startTab='androidtv')
  await page.routeWebSocket('**/api/v1/ws',ws=>{
    const host='192.168.10.2'
    ws.send(JSON.stringify({connected:false,android_tv:{host,connected:true},android_adb:{host,connected:true,authorized:true,enabled:true}}))
  })
  await page.route('**/api/v1/androidtv/adb/apps/favorites',r=>r.fulfill({json:{
    host:'192.168.10.2',apps:[{package:'tv.example',name:'Example'}]
  }}))
  await page.route('**/api/v1/androidtv/adb/apps/icons',r=>r.fulfill({json:{icons:{
    'tv.example':'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
  }}}))
  await page.route('**/api/v1/androidtv/key',r=>{sent.push(r.request().postDataJSON().key);return r.fulfill({json:{ok:true}})})
  await page.goto('/')
  await expect(page.getByLabel('Launch Example').locator('img')).toBeVisible()
  const edit=page.getByText('Edit buttons',{exact:true})
  await edit.click()
  await page.getByLabel('Show Menu',{exact:true}).uncheck()
  await page.getByLabel('Rename Home',{exact:true}).fill('Start')
  await page.getByLabel('Double width Home',{exact:true}).click()
  await page.getByLabel('Move up Home',{exact:true}).click()
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(360)
  await page.reload()
  const keys=page.locator('.layout-buttons')
  await expect(keys.getByLabel('Start',{exact:true})).toBeVisible()
  await expect(keys.getByLabel('Menu',{exact:true})).toHaveCount(0)
  await keys.getByLabel('Power',{exact:true}).click()
  await page.getByText('Cancel',{exact:true}).filter({visible:true}).first().click()
  expect(sent).toEqual([])
  await keys.getByLabel('Start',{exact:true}).click()
  await expect.poll(()=>sent).toEqual(['HOME'])
  await edit.click()
  await page.getByText('Reset to default',{exact:true}).click()
  await expect(page.locator('.dpad-container')).toBeVisible()
})
