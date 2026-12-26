# DLSSNR Manager for Decky Loader

Install, tune and remove **DLSSNR-AMD** per Steam game. This plugin uses the DXGI/ReShade route for offline D3D10/11/12 games on Linux/Proton. It is not a GPU driver or a replacement for a game's renderer.

**Hardware matters.** Choose RDNA 3 (RX 7000) or RDNA 4 (RX 9000), with RADV. The Steam Deck's built-in RDNA 2 GPU is **not supported**. Decky can also run on other devices. The pinned project reports tests on RX 7900 XTX and RX 9070 XT, not every device. See [RDNA 3](https://github.com/mauri870/DLSSNR-RDNA3/blob/5f099e2e4098c85ab79ca2c665aabdc9ac8d25bc/README-RDNA3.md) and [RDNA 4](https://github.com/mauri870/DLSSNR-RDNA3/blob/5f099e2e4098c85ab79ca2c665aabdc9ac8d25bc/README.md) for driver and performance notes. Expect substantial GPU cost. Never use injected DLLs in online or anti-cheat games.

## Install and tune

1. Install the **plugin ZIP**, not GitHub's source archive, using Decky Settings → Developer → Install Plugin from ZIP (enable developer mode first), or Install from URL. The ZIP already contains both 32- and 64-bit ReShade runtimes, not NVIDIA models. Bash and Python 3 are needed at install time.
2. Close the game. Choose its real EXE and GPU. Confirm that it is offline and has no anti-cheat. Existing files are refused unless **Back up and replace** is enabled.
3. **Download and install** explicitly downloads the [310.8.0 archive from RankFTW/rhi-repo](https://github.com/RankFTW/rhi-repo/releases/tag/dlssnr-310.8.0) (~109 MB, third-party mirror). Only use this if entitled to do so. Alternatively **Choose local file** selects your original `nvngx_dlssnr.dll` or a ZIP containing exactly one copy. This runtime requires 310.8.0, not 310.9.16 or the RTX40 variant. Extraction can take several minutes; leave free space for temporary files. The downloaded archive, DLL and extracted pack are SHA-256 checked. The DLL is read as data, never executed. Only the game needs the final `dlssnr-amd/dlssnr.bin` (~141 MiB). No model is included in releases or fetched during build.
4. The plugin configures **empty** Steam launch options and checks the result. If Steam's API is unavailable or you have custom options, merge `WINEDLLOVERRIDES="dxgi=n,b" %command%` manually. Keep a single `%command%`. Start the game. Check `ReShade.log` and `dlssnr-amd.log` next to the EXE if needed.
5. The sidebar edits the add-on's actual `dlssnr-amd.ini`. **Apply neural rendering** and intensity control the model, not preprocessing. Resolution and passes affect cost. Preprocess, exposure, curve, contrast and saturation affect the input. The add-on watches the file; restart if needed. `Ctrl+F10` toggles preprocessing, not a split-screen comparison.
6. Close the game before removal. Decky removes only hash-matching files, restores backups when safe and preserves outside edits. Manifests and backups are under Decky's `data/decky-dlssnr-manager/`. Only an unchanged launch option added by this plugin is cleared. Remove managed installs before uninstalling the plugin.

## Updates

**Check GitHub for updates** queries the latest stable `vX.Y.Z` release of `bit-bot-bit/decky-dlssnr-manager`. **Update** downloads the versioned ZIP, verifies its GitHub asset digest and layout, then asks Decky to confirm and install it. This uses the same Loader request as its store UI, not a background self-overwrite. This bridge is not part of the stable plugin API; on older loaders use the displayed release URL with Install from URL. Store updates require a separate Decky store listing. Updating the plugin does not overwrite existing game files: remove and reinstall per game to change runtime, noting settings first.

## Why ReShade?

ReShade is the integration layer, DLSSNR-AMD the neural renderer. ReShade uses the presented image and estimated motion; it can affect the HUD. It works without integrating into each game's engine. [PengVIn](https://git.gtahub.st/Panzanella/PengVIn) instead integrates Vulkan processing after upscaling and before frame generation, leaving its separate UI alone. That is preferable when you own the renderer, not a drop-in backend for arbitrary Steam games. The upstream runtime also offers OptiScaler for games with supported upscalers; this plugin only installs ReShade.

## Build and test

Linux, Node 22.18+, pnpm 9, Python 3.12+, `git`, `patch`, `curl`, `tar` and MinGW-w64 POSIX C++ for both architectures (Ubuntu: `g++-mingw-w64-x86-64-posix g++-mingw-w64-i686-posix`).

```sh
pnpm install --frozen-lockfile
pnpm typecheck
pnpm build
bash scripts/build-runtime.sh  # optional argument: existing upstream git clone
pnpm package
pnpm test                    # includes checks against release/*.zip
```

Tag `v` plus the exact `package.json` version to publish the installable ZIP via CI. Never add a model file to the repository or release.
