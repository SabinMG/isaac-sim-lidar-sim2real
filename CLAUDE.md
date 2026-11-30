# CLAUDE.md

Guidance for Claude (and other AI coding assistants) working in this repository.

## Project

**Isaac Sim LiDAR Sim-to-Real** (`isaac-sim-lidar-sim2real`): build a digital twin of a real room and measure how well a simulated Unitree L2 LiDAR in NVIDIA Isaac Sim matches the real sensor.

Pipeline:
1. `1_room_capture/` – capture the room with a Meta Quest 3 (Unity + Meta XR SDK / MRUK), export the room mesh as `.obj`. Fallback: phone scan (Polycam / Scaniverse).
2. `2_blender/` – clean the mesh, fix real-world scale, export `.usd`.
3. `3_isaac_sim/` – load the room in Isaac Sim, add an RTX LiDAR configured as the Unitree L2, save simulated point clouds; later, Replicator scripts for synthetic data.
4. `4_real_l2/` – record real point clouds from the physical L2 via its ROS 2 driver.
5. `5_analysis/` – align real and simulated clouds (ICP) and compute distance metrics.

This is a portfolio project for robotics simulation roles. Clarity, reproducibility and an honest results write-up matter more than features.

## About the developer

- 10+ years of Unity / C# / XR, strong in real-time 3D, architecture and networking.
- Newer to: ROS 2, Isaac Sim, Python point-cloud tooling, C++.
- Explain robotics- and Isaac-Sim-specific concepts briefly when introducing them; use Unity analogies where helpful.

## Environment

- Main machine: macOS (Apple Silicon or Intel). Used for Unity, Blender, CloudCompare, Python analysis, Git.
- **Isaac Sim does not run on macOS.** It needs Linux (Ubuntu 22.04) or Windows with an NVIDIA RTX GPU, or a cloud GPU instance. Write Isaac Sim scripts so they can run on a separate machine.
- **ROS 2** (Humble or Jazzy) runs best on Ubuntu; on macOS use a Linux VM/Docker or a separate Ubuntu machine.
- Unitree L2: Ethernet + UDP; connect the computer to the L2's subnet (see the L2 manual for its IP).

## Conventions

- **Units:** metres, right-handed coordinates, Z-up (Isaac Sim / ROS convention). Note: Unity is Y-up, left-handed. Convert when exporting from Unity/Blender and document the conversion.
- **Point cloud files:** `.pcd` for raw scans, `.ply` acceptable. Name as `real_scan_XX.pcd` / `sim_scan_XX.pcd`.
- **Python:** 3.10+, dependencies in `requirements.txt` (open3d, numpy, matplotlib). Scripts take paths as CLI arguments (`argparse`), no hard-coded absolute paths.
- **Isaac Sim scripts:** target the current Isaac Sim 5.x API; check the official docs for the installed version since Replicator/LiDAR APIs change between releases. Note the version used at the top of each script.
- **Unity (C#):** keep the Quest exporter minimal; one MonoBehaviour that writes the global room mesh and scene anchors to `.obj` (+ a JSON of anchor labels/poses).
- Each numbered folder has its own `README.md` with how to run that step.

## Data and Git

- Do **not** commit large files (`.pcd`, `.ply`, `.usd`, `.obj`, `.blend` over ~10 MB, rosbags). Keep 1–2 small samples in `data/samples/`; link the rest from `data/README.md`.
- Keep `.gitignore` covering Unity `Library/`, `Temp/`, `Logs/`, Python caches, and large data folders.
- Commit in small, meaningful steps.

## Honesty rules for the write-up

- Results in the README must come from real runs. Never invent numbers.
- Clearly separate errors caused by the room model (Quest/phone scan inaccuracy) from errors caused by the LiDAR simulation.
- Mark unfinished steps as "next" rather than describing them as done.
