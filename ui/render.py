"""Одни и те же исходники для Streamlit и автономного показа."""
import argparse
import base64
import re
from pathlib import Path

from plotly.offline import get_plotlyjs
from ui import backend, config

STATIC = Path(__file__).with_name("static")
FONTS = Path(__file__).resolve().parents[1] / "static"


def asset(name):
    return (STATIC / name).read_text(encoding="utf-8")


def fonts(inline=True):
    """Шрифты из static/fonts. В автономный файл вшиваем их целиком, Streamlit отдаёт их сам по адресу app/static."""
    css = asset("fonts.css")
    if not inline:
        return css.replace("url(fonts/", "url(app/static/fonts/")
    return re.sub(r"url\((fonts/[^)]+)\)", lambda m: "url(data:font/woff2;base64,"
                  + base64.b64encode((FONTS / m[1]).read_bytes()).decode() + ")", css)


def bundle(data=None, *, show=False):
    css = "\n".join(map(asset, ("design.css", "features.css", "time_machine.css", "presentation.css", "finder.css",
                                "neon.css", "cyber.css", "links.css", "story.css",
                                "trail_base.css", "trail_frame.css", "calm.css")))
    player = "\n".join(map(asset, ("playback.js", "links.js", "time_machine.js", "trail.js", "engraving.js",
                                  "workspace.js", "bridge.js")))
    player = player.replace("// __STORY__", asset("story.js"))
    player = player.replace("// __TOOLS__", asset("tools.js"))
    player = player.replace("// __PRESENTATION__", asset("presentation.js"))
    player = player.replace("// __LINKS__", asset("links_view.js"))
    player = player.replace("// __TOUR__", asset("tour.js"))
    player = player.replace("// __FINDER__", asset("finder.js"))
    # Plotly весит 4,7 МБ. На сайте линии рисует SVG, поэтому библиотеку вшиваем только в автономный файл.
    alone = data is not None
    library = get_plotlyjs().replace("</script", "<\\/script") if alone else ""
    style = fonts() if alone else fonts(inline=False).replace("url(app/static/", "url(../../app/static/")
    html = (asset("index.html").replace("__TEAM__", config.TEAM)
            .replace("__TRACE_STYLE__", style + css).replace("__TRACE_PLAYER__", player)
            .replace("__TRACE_LIBRARY__", library))
    if show and data is not None:
        html = html.replace("<body>", '<body data-start="show">')
    return html.replace("__TRACE_DATA__", backend.safe_json(data))


def sample():
    dataset = backend.load(backend.DEMO)
    links = backend.wallets(dataset, backend.CRYPTO)[0] if config.CRYPTO else []
    quality = backend.quality(backend.QUALITY) if config.QUALITY else None
    return dataset.snapshot(links, quality)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Собрать автономный показ на данных организаторов")
    parser.add_argument("output", type=Path)
    parser.add_argument("--show", action="store_true", help="Открывать HTML в режиме показа")
    args = parser.parse_args()
    args.output.write_text(bundle(sample(), show=args.show), encoding="utf-8", newline="\n")
