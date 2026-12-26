from pathlib import Path
import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
import sys


def draw(out):
    plt.rcParams.update(
        {"mathtext.fontset": "stix", "font.family": "STIXGeneral", "text.color": "black"}
    )
    forms = [
        r"$B_L=L+\sum_{i=2}^k\min(g_i,L),\qquad A_L=W-1+L.$",
        r"$\widehat{U}=\frac{R}{H}\left[\mu+\sum_{i=2}^k h(g_i)\right],\qquad \widehat{A}=\frac{R}{H}(W-1+\mu).$",
        r"$\ell_{im}=\log(t_{im}/\min_j t_{ij}),\qquad C(S)=\min_m\sum_{i\in S}\ell_{im}.$",
        r"$G=\exp\!\left(\frac{1}{n}\sum_{i=1}^{n}\log\frac{t_{i,\mathrm{fixed}}}{t_{i,\mathrm{live}}}\right).$",
    ]
    for j, math in enumerate(forms, 1):
        fig = plt.figure(figsize=(6.12, 0.59 if j in (2, 4) else 0.56))
        text = fig.text(0.47, 0.51, math, ha="center", va="center", fontsize=14.3)
        tag = fig.text(0.98, 0.51, f"({j})", va="center", ha="right", fontsize=12)
        fig.canvas.draw()
        a = text.get_window_extent()
        b = tag.get_window_extent()
        assert a.x0 > 0 and a.x1 < b.x0 and a.y0 > 0 and a.y1 < fig.bbox.y1, (j, a, b, fig.bbox)
        fig.savefig(out / f"eq{j}.png", dpi=360)
        plt.close(fig)


if __name__ == "__main__":
    draw(Path(sys.argv[1]))
