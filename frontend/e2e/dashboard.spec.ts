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
