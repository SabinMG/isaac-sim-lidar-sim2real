# Isaac Sim LiDAR Sim-to-Real

**A room digital twin built from a Meta Quest 3 scan, testing a simulated Unitree L2 LiDAR in NVIDIA Isaac Sim against the real sensor.**

> Status: 🚧 in progress

<p align="center">
  <img src="docs/images/hardware_l2_quest3.jpg" width="640"
       alt="Unitree L2 LiDAR on a round base plate next to a Meta Quest 3 headset, on a 45 x 60 cm cutting mat">
  <br><em>The hardware: Unitree L2 LiDAR (left) and Meta Quest 3 (right), on a 45 × 60 cm cutting mat for scale.</em>
</p>

<!-- Add a GIF or the 3 key images here once available:
     Quest capture → Isaac Sim digital twin → real-vs-sim difference map -->

## Why

Robots are increasingly trained and tested in simulation before they touch the real world. That only works if the simulation behaves like reality. This project measures that gap (the "sim-to-real gap") for a real LiDAR sensor:

1. Capture a real room and turn it into a simulation-ready digital twin.
2. Simulate a Unitree L2 LiDAR in that twin, configured from the real sensor's specs.
3. Record the same view with the physical L2.
4. Compare both point clouds and measure how close the simulation is.
5. (Next) Generate labelled synthetic data with domain randomisation.

## Pipeline

| Step | What | Tools | Folder |
|---|---|---|---|
| 1 | Capture the room | Meta Quest 3, Unity, Meta XR SDK / MRUK (or phone scan) | [`1_room_capture/`](1_room_capture/) |
| 2 | Clean and scale the model, export to USD | Blender | [`2_blender/`](2_blender/) |
| 3 | Digital twin + simulated L2 LiDAR | NVIDIA Isaac Sim (Omniverse, OpenUSD) | [`3_isaac_sim/`](3_isaac_sim/) |
| 4 | Record real L2 scans | Unitree L2, ROS 2 | [`4_real_l2/`](4_real_l2/) |
| 5 | Compare real vs simulated | Open3D, CloudCompare, Python | [`5_analysis/`](5_analysis/) |
| 6 | Synthetic data (next) | Isaac Sim Replicator | [`3_isaac_sim/scripts/`](3_isaac_sim/scripts/) |

## Quick start: scan a room → simulation-ready USD

One-time setup: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` (plus Blender, and Claude
Code logged in or an `ANTHROPIC_API_KEY`). Then, for each room:

1. **Quest:** run Space Setup, then the exporter app.
2. **Photos:** take 4–8 photos of the room with your phone.
3. **Mac** (Quest and phone connected by USB):
   ```bash
   source .venv/bin/activate
   sim2real quest pull
   sim2real photos fetch --count 6 --out data/photos/myroom
   sim2real room auto --room myroom --photos data/photos/myroom --context "door closed"
   ```
4. **Edit (optional):** `sim2real room edit --room myroom`, change things in Blender, then press Cmd+S.
5. **Result:** `data/room_model/myroom/room_final.usd` is ready for Isaac Sim.

Details: [`2_blender/README.md`](2_blender/README.md).

## Sensor: Unitree L2

| Spec | Value |
|---|---|
| Field of view | 360° × 96° |
| Range | 0.05 – 30 m (90% reflectivity) |
| Rate | 64,000 points/s |
| Accuracy | ~ ±2 cm |
| Scan pattern | non-repetitive |
| Extras | built-in IMU, Ethernet/UDP, ROS 2 driver |

These values are used to configure the simulated sensor in `3_isaac_sim/lidar_config/unitree_l2.json`.

## Results

_To be filled in._

- Mean point-to-point distance (real vs sim): **TBD cm**
- Where the simulation differs most, and why: **TBD**

## Repository structure

```
isaac-sim-lidar-sim2real/
├── README.md
├── CLAUDE.md                 ← notes for AI coding assistants
├── requirements.txt
├── docs/images/              ← screenshots / GIFs for this README
├── 1_room_capture/           ← Unity Quest 3 room mesh exporter (or phone scan)
├── 2_blender/                ← cleanup, scale, USD export
├── 3_isaac_sim/              ← digital twin scene, L2 config, capture + Replicator scripts
├── 4_real_l2/                ← ROS 2 recording of the physical L2
├── 5_analysis/               ← alignment (ICP) + distance metrics
└── data/                     ← small samples only; large files linked externally
```

## Next steps

- [ ] Quest 3 room mesh export
- [ ] Blender cleanup + USD export
- [ ] Isaac Sim scene + simulated L2
- [ ] Real L2 recording
- [ ] Real vs sim comparison + results
- [ ] Replicator synthetic data with domain randomisation
- [ ] Train on sim, evaluate on real

## Author

Sabin M. George · [github.com/SabinMG](https://github.com/SabinMG)
