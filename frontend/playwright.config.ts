import {defineConfig} from '@playwright/test'
export default defineConfig({
  testDir:'e2e',
  use:{baseURL:'http://127.0.0.1:19091',channel:process.env.CHROME_CHANNEL},
  webServer:{
    command:'python -m uvicorn main:app --port 19091 --host 127.0.0.1',
    cwd:'../backend',
    url:'http://127.0.0.1:19091/api/v1/health',
    env:{DENON_DASHBOARD_DEMO_MODE:'true',STATIC_DIR:'../frontend/dist'}
  }
})
