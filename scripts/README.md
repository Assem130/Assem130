# The canal at dusk

The [Leiden workflow](../.github/workflows/leiden.yml) runs every two hours. Both scenes use the same snapshot in [state.json](https://raw.githubusercontent.com/resemq/resemq/output/state.json). The original floating houses and weather captions remain available on the output branch.

- [Open-Meteo](https://open-meteo.com/) provides the current weather in Leiden. Clouds, mist, rain, ripples and snow change while the sky stays at dusk.
- [Astronomy Engine](https://github.com/cosinekitty/astronomy) calculates the Moon’s phase at render time. Its position over the bridge is artistic.
- Eleven windows follow the last eleven days in GitHub’s contribution calendar, starting with the left attic today. One or two contributions light a window amber and three or more make it brighter. The extra ground-floor window echoes recent activity.
- The tree and foreground foliage follow the local season in the Netherlands.

Run these from the repository root with Python 3.12 and Pillow.

```sh
python -m pip install pillow astronomy-engine==2.1.19
python scripts/render_leiden.py --out dist
python scripts/render_dusk.py
```

Set `GITHUB_TOKEN` to use live contributions locally. Local runs can use sample data offline. GitHub Actions retries failed requests and leaves the last successful output in place if a source remains unavailable.

The profile uses `quiet.gif` and the matching reduced-motion `quiet.png` on the output branch. The copies on main preserve the original artwork.
