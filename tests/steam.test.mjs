import test from 'node:test';
import assert from 'node:assert/strict';
import { configureLaunch, launchOption, promptUpdate } from '../src/steam.ts';

function client(value) {
  const storage = new Map();
  const writes = [];
  globalThis.localStorage = {
    getItem: key => storage.get(key), setItem: (key, v) => storage.set(key, v), removeItem: key => storage.delete(key),
  };
  globalThis.SteamClient = { Apps: {
    RegisterForAppDetails(id, callback) {
      assert.equal(id, 42);
      callback({ strLaunchOptions: value });
      return { unregister() {} };
    },
    SetAppLaunchOptions(id, next) { writes.push([id, next]); value = next; },
  }};
  return writes;
}

test('configure empty options, undo only our own unchanged setting', async () => {
  const writes = client('');
  await configureLaunch('42', true);
  await configureLaunch('42', false);
  assert.deepEqual(writes, [[42, launchOption], [42, '']]);
});

test('never replace custom or pre-existing options', async () => {
  for (const existing of ['mangohud %command%', launchOption]) {
    const writes = client(existing);
    await configureLaunch('42', true);
    await configureLaunch('42', false);
    assert.deepEqual(writes, []);
  }
  const writes = client('');
  await configureLaunch('42', true);
  SteamClient.Apps.SetAppLaunchOptions(42, 'custom');
  await configureLaunch('42', false);
  assert.deepEqual(writes, [[42, launchOption], [42, 'custom']]);
});

test('Steam API unavailable: show exact override instead of claiming success', async () => {
  delete globalThis.SteamClient;
  assert.ok((await configureLaunch('42', true)).includes(launchOption));
});

test('ask Decky for UPDATE confirmation, never auto-confirm', async () => {
  const calls = [];
  globalThis.window = { DeckyBackend: { call: async (...args) => calls.push(args) } };
  const update = {artifact: 'file:///data/update.zip', hash: 'a'.repeat(64), version: '1.2.3'};
  await promptUpdate(update);
  assert.deepEqual(calls, [['utilities/install_plugin', update.artifact, 'DLSSNR Manager', '1.2.3', update.hash, 2]]);
  delete window.DeckyBackend;
  await assert.rejects(promptUpdate(update), /Install from URL/);
});
