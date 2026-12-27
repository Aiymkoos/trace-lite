"""Одни и те же исходники для Streamlit и автономного показа."""
import argparse
from pathlib import Path

from plotly.offline import get_plotlyjs
from ui import backend, config

STATIC = Path(__file__).with_name("static")


def asset(name):
    return (STATIC / name).read_text(encoding="utf-8")


def bundle(data=None):
    css = "\n".join(map(asset, ("design.css", "features.css", "time_machine.css")))
    player = "\n".join(map(asset, ("playback.js", "time_machine.js", "trail.js", "engraving.js",
                                  "workspace.js", "bridge.js")))
    player = player.replace("// __TOOLS__", asset("tools.js"))
    html = (asset("index.html").replace("__TEAM__", config.TEAM)
            .replace("__TRACE_STYLE__", css).replace("__TRACE_PLAYER__", player)
            .replace("__TRACE_LIBRARY__", get_plotlyjs().replace("</script", "<\\/script")))
    return html.replace("__TRACE_DATA__", backend.safe_json(data))


def sample():
    dataset = backend.load(backend.DEMO)
    links = backend.wallets(dataset, backend.CRYPTO) if config.CRYPTO else []
    quality = backend.quality(backend.QUALITY) if config.QUALITY else None
    return dataset.snapshot(links, quality)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Собрать автономный показ на данных организаторов")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(bundle(sample()), encoding="utf-8", newline="\n")
