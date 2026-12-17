import { defineConfig } from 'wxt';

export default defineConfig({
  manifestVersion: 3,
  manifest: {
    name: 'ComputeCarbon: AI environmental meter',
    short_name: 'ComputeCarbon',
    description: 'See the estimated electricity, carbon and water behind your ChatGPT, Claude and DukeGPT answers. Local, private, free.',
    version: '0.3.0',
    permissions: ['storage', 'alarms'],
    // Only the public data bundle; the AI sites are covered by the content-script matches.
    host_permissions: ['https://willbreeden935-droid.github.io/*'],
    action: { default_title: 'ComputeCarbon' },
    icons: { 16: 'icon-16.png', 48: 'icon-48.png', 128: 'icon-128.png' },
  },
});
