const fs = require('fs');
const path = require('path');

function readDotEnv() {
  const envPath = path.join(__dirname, '.env');
  if (!fs.existsSync(envPath)) return {};

  return fs
    .readFileSync(envPath, 'utf8')
    .split(/\r?\n/)
    .reduce((acc, line) => {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith('#')) return acc;
      const eq = trimmed.indexOf('=');
      if (eq === -1) return acc;
      const key = trimmed.slice(0, eq).trim();
      const value = trimmed.slice(eq + 1).trim();
      acc[key] = value;
      return acc;
    }, {});
}

const env = { ...readDotEnv(), ...process.env };
const defaultSupabaseUrl = 'https://ovdfsehovsrdzcoqdlfh.supabase.co';
const isValidSupabaseUrl = (value) =>
  /^https:\/\/[a-z0-9]+\.supabase\.co$/i.test(value || '') &&
  !value.includes('xxxxx') &&
  !value.includes('your-project');

module.exports = ({ config }) => ({
  ...config,
  scheme: 'funghitracker',
  ios: {
    ...config.ios,
    associatedDomains: ['applinks:web-funghi-index.pages.dev'],
  },
  android: {
    ...config.android,
    intentFilters: [
      {
        action: 'VIEW',
        autoVerify: true,
        data: [
          { scheme: 'https', host: 'web-funghi-index.pages.dev', pathPrefix: '/auth/confirm' },
          { scheme: 'https', host: 'web-funghi-index.pages.dev', pathPrefix: '/auth/recovery' },
        ],
        category: ['BROWSABLE', 'DEFAULT'],
      },
    ],
  },
  extra: {
    ...config.extra,
    supabaseUrl: isValidSupabaseUrl(env.EXPO_PUBLIC_SUPABASE_URL)
      ? env.EXPO_PUBLIC_SUPABASE_URL
      : defaultSupabaseUrl,
    supabaseAnonKey: env.EXPO_PUBLIC_SUPABASE_ANON_KEY,
  },
  updates: {
    ...config.updates,
    enabled: env.FUNGHITRACKER_OTA_MODE === 'preview',
  },
});
