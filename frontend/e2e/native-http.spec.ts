import { expect, test } from '@playwright/test';
import fixture from '../../contracts/fixtures/game-snapshot.json' with { type: 'json' };

test('HTTP adapter can call native browser fetch with a valid CSRF request', async ({ page }) => {
  const response={...fixture,request_id:'req_browser'};
  await page.route('**/api/sessions', async route => {
    expect(route.request().postDataJSON()).toEqual({scenario_id:'scenario_a',request_id:'req_browser'});
    expect(route.request().headers()['x-csrf-token']).toBe('csrf_browser');
    await route.fulfill({status:201,contentType:'application/json',body:JSON.stringify(response)});
  });
  await page.goto('/');
  const result=await page.evaluate(async()=>{
    const module=await import('/src/services/game/client.ts');
    const api=new module.HttpGameApi(undefined,()=> 'csrf_browser');
    return api.createSession('scenario_a','req_browser');
  });
  expect(result.request_id).toBe('req_browser');
  expect(result.session_id).toBe(fixture.session_id);
});
