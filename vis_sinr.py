import argparse
import math
import re
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt


LOG_RECORD = re.compile(r"\+(\d+(?:\.\d+)?)s.*?\b(SIMPLE_MCS|SIMPLE_BLER) (.*)")


def read_series(path, column):
    if not path.is_file():
        raise SystemExit(f"Не найден файл: {path}")
    series = defaultdict(list)
    columns = []
    with path.open(encoding="utf-8") as file:
        for line in file:
            if line.startswith("%"):
                columns = line[1:].split()
                continue
            values = line.split()
            if not columns or len(values) < len(columns):
                continue
            row = dict(zip(columns, values))
            cell = row.get("cellId", row.get("CellId"))
            label = f"Сота {cell}, UE {row['IMSI']}"
            series[label].append((float(row["time"]), float(row[column])))
    if not series:
        raise SystemExit(f"В файле нет данных: {path}")
    return series


def read_log(path):
    base_mcs = []
    bler = []
    if not path.is_file():
        return base_mcs, bler

    with path.open(encoding="utf-8", errors="replace") as file:
        for line in file:
            match = LOG_RECORD.search(line)
            if not match:
                continue

            timestamp, kind, message = match.groups()
            fields = dict(re.findall(r"(\w+)=(\S+)", message))
            time = float(timestamp)
            if kind == "SIMPLE_MCS":
                base_mcs.append((time, int(fields["base"])))
            elif "samples" in fields:
                samples = int(fields["samples"])
                if samples > 0:
                    bler.append((time, samples, 100 * float(fields["bler"])))
    return base_mcs, bler


def plot_series(axis, path, column, *, in_db=False):
    for label, series in read_series(path, column).items():
        points = sorted(series, key=lambda point: point[0])
        if in_db:
            points = [(t, 10 * math.log10(value)) for t, value in points if value > 0]
        if not points:
            continue
        times, values = zip(*points)
        if in_db:
            axis.plot(times, values, label=label)
        else:
            axis.step(times, values, where="post", label=label)


def style_axis(axis, title, unit):
    axis.set(title=title, ylabel=unit)
    axis.grid(alpha=0.3)
    if axis.get_legend_handles_labels()[1]:
        axis.legend()


parser = argparse.ArgumentParser(description="Графики SINR, MCS и BLER")
parser.add_argument("folder", nargs="?", type=Path, default=Path(__file__).resolve().parent)
parser.add_argument("--output", type=Path, help="Сохранить график в указанный файл")
parser.add_argument("--no-show", action="store_true", help="Сохранить график без открытия окна")
parser.add_argument("--up-threshold", type=float, help="Порог повышения MCS для старых прогонов")
parser.add_argument("--down-threshold", type=float, help="Порог снижения MCS для старых прогонов")
args = parser.parse_args()
up, down = args.up_threshold, args.down_threshold
if any(value is not None and not 0 <= value <= 1 for value in (up, down)):
    parser.error("Пороги BLER должны находиться в диапазоне от 0 до 1")
if up is not None and down is not None and up >= down:
    parser.error("Порог повышения MCS должен быть меньше порога снижения")

folder = args.folder.resolve()
base_mcs, bler = read_log(folder / "run.log")
rows = 3 if bler else 2
fig, axes = plt.subplots(rows, 1, figsize=(12, 3 * rows), sharex=True, layout="constrained")
sinr_axis, mcs_axis = axes[:2]

plot_series(sinr_axis, folder / "DlRsrpSinrStats.txt", "sinr", in_db=True)
style_axis(sinr_axis, "SINR DL", "дБ")

plot_series(mcs_axis, folder / "DlMacStats.txt", "mcsTb1")
if base_mcs:
    mcs_axis.step(*zip(*base_mcs), where="post", linestyle="--", color="#414d60",
                 label="DL: базовый MCS по CQI")
mcs_axis.set(ylim=(-0.7, 28.7), yticks=range(0, 29, 4))
style_axis(mcs_axis, "MCS DL", "MCS")

if bler:
    bler_axis = axes[-1]
    times, samples, values = zip(*bler)
    bler_axis.step(times, values, where="post", color="#bd3838", label="BLER первых передач")
    for value, label in [(up, "Порог повышения MCS"),
                         (down, "Порог снижения MCS")]:
        if value is not None:
            bler_axis.axhline(100 * value, linestyle="--", label=f"{label}: {100 * value:g}%")
    bler_axis.set_ylim(bottom=-0.5)
    style_axis(bler_axis, f"BLER DL: окно до {max(samples)} первых передач", "Ошибки, %")
axes[-1].set_xlabel("Время, с")

output = args.output or (folder / "sinr_mcs_bler.png" if args.no_show else None)
if output is not None:
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=160)
    print(f"График сохранён: {output}")
if not args.no_show:
    plt.show()
