import config from './site.config.mjs';
import { defineConfig } from 'astro/config';
import { fileURLToPath } from 'node:url';
export default defineConfig({
  site: 'https://' + config.domain,
  output: 'static',
  trailingSlash: 'always',
  outDir: './dist',
  build: { format: 'directory', inlineStylesheets: 'never' },
  devToolbar: { enabled: false },
  vite: { build: { assetsInlineLimit: 0 }, server: { fs: { allow: [fileURLToPath(new URL('../', import.meta.url))] } } }
});
