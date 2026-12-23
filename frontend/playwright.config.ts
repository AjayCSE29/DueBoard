import { defineConfig } from '@playwright/test'

const port = 4329
const demoPort = 4330
const baseURL = `http://127.0.0.1:${port}`
const demoBaseURL = `http://127.0.0.1:${demoPort}`
const apiBaseURL = 'http://127.0.0.1:8765'

const databaseUrl =
  process.env.DATABASE_URL ??
  'postgresql+psycopg://dueboard_app:dueboard_dev_app@127.0.0.1:5432/dueboard'
const migrationDatabaseUrl =
  process.env.MIGRATION_DATABASE_URL ??
  'postgresql+psycopg://dueboard_migrator:dueboard_dev_migrator@127.0.0.1:5432/dueboard'
const cleanupDatabaseUrl =
  process.env.DEMO_CLEANUP_DATABASE_URL ??
  'postgresql+psycopg://dueboard_demo_cleanup_executor:dueboard_dev_cleanup@127.0.0.1:5432/dueboard'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  timeout: 30_000,
  expect: { timeout: 5_000 },
  reporter: [['list'], ['html', { outputFolder: 'playwright-report', open: 'never' }]],
  outputDir: 'test-results',
  use: {
    baseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    viewport: { width: 1280, height: 900 },
  },
  projects: [
    {
      name: 'normal',
      testIgnore: '**/demo-*.spec.ts',
    },
    {
      name: 'demo',
      testMatch: '**/demo-*.spec.ts',
      use: { baseURL: demoBaseURL },
    },
  ],
  webServer: [
    {
      command:
        'uv run alembic upgrade head && uv run uvicorn app.main:app --host 127.0.0.1 --port 8765',
      cwd: '../backend',
      url: `${apiBaseURL}/health/ready`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        ENVIRONMENT: 'test',
        DATABASE_URL: databaseUrl,
        MIGRATION_DATABASE_URL: migrationDatabaseUrl,
        DEMO_CLEANUP_DATABASE_URL: cleanupDatabaseUrl,
        DEMO_ENABLED: 'true',
        DEMO_TOKEN_TTL_SECONDS: '1800',
        DEMO_IP_HASH_SECRET: 'e2e-demo-ip-hash-secret-0123456789abcdef',
        DEMO_TRUSTED_PROXY_CIDRS: '["127.0.0.1/32","::1/128"]',
        DEMO_ISSUE_WINDOW_SECONDS: '900',
        DEMO_ISSUE_PER_IP_LIMIT: '5',
        DEMO_MAX_ACTIVE_SESSIONS: '50',
        DEMO_DAILY_LIMIT: '500',
        CORS_ORIGINS: JSON.stringify([baseURL, demoBaseURL]),
        LOG_LEVEL: 'WARNING',
      },
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${port}`,
      url: baseURL,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        VITE_API_BASE_URL: baseURL,
        VITE_SUPABASE_URL: 'https://e2e.supabase.co',
        VITE_SUPABASE_ANON_KEY: 'e2e-public-anon-key',
        VITE_DEMO_ENTRY_ENABLED: 'false',
      },
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${demoPort} --bypass-lock`,
      url: demoBaseURL,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        VITE_API_BASE_URL: apiBaseURL,
        VITE_DEMO_ENTRY_ENABLED: 'true',
      },
    },
  ],
})
