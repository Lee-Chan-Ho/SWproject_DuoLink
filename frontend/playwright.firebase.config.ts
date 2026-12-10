import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir:'./e2e-firebase',outputDir:'../.local/playwright-firebase',workers:1,retries:0,
  use:{baseURL:'http://127.0.0.1:5182',channel:'msedge',headless:true,viewport:{width:1366,height:768}},
  webServer:{command:'npm run dev -- --port 5182',url:'http://127.0.0.1:5182',reuseExistingServer:false,timeout:30000,env:{VITE_AUTH_MODE:'firebase',VITE_GAME_API_MODE:'mock'}},
});
