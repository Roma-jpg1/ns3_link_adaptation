import argparse
import math
import re
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.ticker import AutoMinorLocator, MaxNLocator, MultipleLocator


def read_args():
    parser = argparse.ArgumentParser(description="Графики SINR, MCS и BLER из результатов ns-3.")
    parser.add_argument(
        "folder",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="Папка с файлами статистики и run.log",
    )
    parser.add_argument("--output", type=Path, help="Сохранить график в указанный файл")
    parser.add_argument("--no-show", action="store_true", help="Сохранить график без открытия окна")
    parser.add_argument("--up-threshold", type=float, help="Порог повышения MCS, например 0.07")
    parser.add_argument("--down-threshold", type=float, help="Порог снижения MCS, например 0.12")
    args = parser.parse_args()

    for threshold in (args.up_threshold, args.down_threshold):
        if threshold is not None and not 0 <= threshold <= 1:
            parser.error("Пороги BLER должны находиться в диапазоне от 0 до 1")

    if args.up_threshold is not None and args.down_threshold is not None:
        if args.up_threshold >= args.down_threshold:
            parser.error("Порог повышения MCS должен быть меньше порога снижения")

    return args


def read_stats(path):
    """Читаем таблицу и собираем строки отдельно для каждого UE."""
    if not path.is_file():
        raise SystemExit(f"Не найден файл: {path}")

    groups = {}
    columns = []
    with path.open(encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if line.startswith("%"):
                columns = line[1:].split()
                continue

            values = line.split()
            if not columns or len(values) < len(columns):
                continue

            row = dict(zip(columns, values))
            cell = row.get("cellId", row.get("CellId"))
            ue = f"Сота {cell}, UE {row['IMSI']}"
            groups.setdefault(ue, []).append(row)

    if not groups:
        raise SystemExit(f"В файле нет данных: {path}")

    for rows in groups.values():
        rows.sort(key=lambda row: float(row["time"]))

    return groups


def read_adaptation_log(path):
    """Читаем решения по MCS и измерения BLER из run.log."""
    decisions = []
    windows = []
    if not path.exists():
        return decisions, windows

    timestamp = r"\+(?P<time>\d+(?:\.\d+)?)s.*?"
    mcs_pattern = re.compile(
        timestamp + r"SIMPLE_MCS cqi=(?P<cqi>\d+) base=(?P<base>\d+) "
        r"selected=(?P<selected>\d+)"
    )
    bler_pattern = re.compile(
        timestamp + r"SIMPLE_BLER samples=(?P<samples>\d+) errors=(?P<errors>\d+) "
        r"bler=(?P<bler>[\d.eE+-]+)"
    )

    with path.open(encoding="utf-8", errors="replace") as file:
        for line in file:
            if "SIMPLE_MCS" in line:
                match = mcs_pattern.search(line)
                if match:
                    decisions.append({
                        "time": float(match["time"]),
                        "cqi": int(match["cqi"]),
                        "base": int(match["base"]),
                        "selected": int(match["selected"]),
                    })
            elif "SIMPLE_BLER" in line:
                match = bler_pattern.search(line)
                if match:
                    windows.append({
                        "time": float(match["time"]),
                        "samples": int(match["samples"]),
                        "errors": int(match["errors"]),
                        "bler": float(match["bler"]),
                    })

    return decisions, windows


def style_axis(axis, title, unit):
    axis.set_ylabel(unit)
    axis.set_axisbelow(True)
    axis.set_facecolor("#fafbfe")
    axis.spines[["top", "right"]].set_visible(False)
    axis.spines[["left", "bottom"]].set_color("#bbc6d4")
    axis.yaxis.set_minor_locator(AutoMinorLocator())
    axis.grid(which="major", color="#d5dfeb", linewidth=0.8)
    axis.grid(which="minor", color="#e8eef5", linewidth=0.55)
    axis.tick_params(which="both", color="#9aaabd", labelcolor="#344154")
    axis.tick_params(which="minor", length=2)

    handles, labels = axis.get_legend_handles_labels()
    title_pad = 8
    if labels:
        columns = min(3, len(labels))
        title_pad += 14 * math.ceil(len(labels) / columns)
        axis.legend(
            handles,
            labels,
            loc="lower left",
            bbox_to_anchor=(0, 1),
            ncols=columns,
            fontsize=9,
            frameon=False,
            borderaxespad=0,
        )
    axis.set_title(title, loc="left", fontweight="bold", pad=title_pad)


def plot_sinr(axis, folder):
    files = [
        ("DlRsrpSinrStats.txt", "DL", "sinr"),
        ("UlSinrStats.txt", "UL", "sinrLinear"),
    ]
    for name, direction, column in files:
        for ue, rows in read_stats(folder / name).items():
            times = []
            values = []
            for row in rows:
                sinr = float(row[column])
                if sinr > 0:
                    times.append(float(row["time"]))
                    values.append(10 * math.log10(sinr))

            label = f"{ue}, {direction}"
            if direction == "DL":
                axis.plot(times, values, linewidth=0.8, alpha=0.8, label=label)
            else:
                axis.plot(times, values, linewidth=1.3, marker="o", markersize=2.4, label=label)

    axis.margins(y=0.08)
    axis.yaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10]))
    style_axis(axis, "SINR DL и UL", "дБ")


def plot_mcs(axis, folder, decisions):
    files = [
        ("DlMacStats.txt", "DL", "mcsTb1"),
        ("UlMacStats.txt", "UL", "mcs"),
    ]
    for name, direction, column in files:
        for ue, rows in read_stats(folder / name).items():
            times = [float(row["time"]) for row in rows]
            values = [int(row[column]) for row in rows]
            axis.step(
                times,
                values,
                where="post",
                linewidth=1.0 if direction == "DL" else 1.3,
                alpha=0.75 if direction == "DL" else 0.95,
                label=f"{ue}, {direction}: выбранный MCS",
            )

    if decisions:
        axis.step(
            [row["time"] for row in decisions],
            [row["base"] for row in decisions],
            where="post",
            linestyle="--",
            color="#414d60",
            linewidth=0.9,
            alpha=0.85,
            label="DL: базовый MCS по CQI",
        )

    axis.set_yticks(range(0, 29, 4))
    axis.set_ylim(-0.7, 28.7)
    style_axis(axis, "MCS DL и UL", "MCS")


def plot_bler(axis, windows, up_threshold, down_threshold):
    times = [row["time"] for row in windows]
    values = [100 * row["bler"] for row in windows]
    peak = max(values)
    axis.step(
        times,
        values,
        where="post",
        color="tab:red",
        linewidth=1.5,
        label="BLER первых попыток передачи",
    )

    thresholds = [
        (up_threshold, "tab:green", "Порог повышения MCS"),
        (down_threshold, "tab:orange", "Порог снижения MCS"),
    ]
    for threshold, color, label in thresholds:
        if threshold is not None:
            percent = 100 * threshold
            peak = max(peak, percent)
            axis.axhline(
                percent,
                color=color,
                linestyle="--",
                linewidth=1.2,
                label=f"{label}: {percent:g}%",
            )

    step = 5 if peak <= 40 else 10
    top = step * math.ceil(peak / step + 0.5)
    axis.set_ylim(0, min(100, max(10, top)))
    axis.yaxis.set_major_locator(MultipleLocator(step))
    window_size = max(row["samples"] for row in windows)
    style_axis(axis, f"BLER DL: окно до {window_size} первых передач", "Ошибки, %")

args = read_args()
folder = args.folder.resolve()
decisions, windows = read_adaptation_log(folder / "run.log")

plot_count = 3 if windows else 2
fig, axes = plt.subplots(
    plot_count, 1, figsize=(12, 3 * plot_count), sharex=True, layout="constrained"
)
plot_sinr(axes[0], folder)
plot_mcs(axes[1], folder, decisions)
if windows:
    plot_bler(axes[2], windows, args.up_threshold, args.down_threshold)

bottom_axis = axes[-1]
bottom_axis.margins(x=0.01)
bottom_axis.set_xlabel("Время, с")
bottom_axis.xaxis.set_major_locator(MaxNLocator(nbins=12))
bottom_axis.xaxis.set_minor_locator(AutoMinorLocator())

output = args.output
if args.no_show and output is None:
    output = folder / "sinr_mcs_bler.png"
if output is not None:
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=160)
    print(f"График сохранён: {output}")

print(f"Данные: {folder}")
print(f"Решений MCS в логе: {len(decisions)}; окон BLER: {len(windows)}")
if args.no_show:
    plt.close(fig)
else:
    plt.show()
