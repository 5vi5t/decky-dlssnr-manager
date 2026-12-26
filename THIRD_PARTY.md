# Third-party notices

The release workflow builds the ReShade subset of [mauri870/DLSSNR-RDNA3](https://github.com/mauri870/DLSSNR-RDNA3/tree/5f099e2e4098c85ab79ca2c665aabdc9ac8d25bc) (MIT). It includes ReShade, DLSS5-Feeder, MinHook, Dear ImGui, vort_Shaders and FSR1 code. See `runtime/licenses/` and the notices in each `runtime/<architecture>/reshade/` tree.

Model setup follows the approach in [PengVIn's DLSSNR installer](https://git.gtahub.st/Panzanella/PengVIn/src/commit/868b0c824a88fde6517187d9b02a0397a2e3ffbc/apps/pengvin/src/setup/dlssnr.rs): pinned downloads, bounded ZIP member reads, original DLL hash checks and local extraction. No PengVIn code or proprietary model data is bundled. This plugin uses the 310.8.0 archive compatible with its pinned extractor. NVIDIA's files are obtained separately by the user or on explicit request from RankFTW/rhi-repo. All rights in them remain with their respective owners.
