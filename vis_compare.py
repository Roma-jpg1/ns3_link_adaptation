import argparse
import math
from collections import defaultdict, deque
from pathlib import Path

import matplotlib.pyplot as plt


def read_table(path, imsi): 
    # Читаем строки выбранного UE из файла статистики ns-3.
    if not path.is_file():
        raise SystemExit(f"Не найден файл: {path}")
    rows = []
    columns = []
    with path.open() as file:
        for line in file:
            if line.startswith("%"):
                columns = line[1:].split()
                continue
            values = line.split()
            if not columns or len(values) < len(columns):
                continue
            row = dict(zip(columns, values))
            if int(row["IMSI"]) == imsi:
                rows.append(row)
    if not rows:
        raise SystemExit(f"Нет данных UE {imsi}: {path}")
    return rows


def read_run(folder, imsi, window):
    # MCS и BLER берём только для первых передач, скорость — по принятым байтам RLC.
    sinr = []
    for row in read_table(folder / "DlRsrpSinrStats.txt", imsi):
        value = float(row["sinr"])
        if value > 0:
            sinr.append((float(row["time"]), 10 * math.log10(value)))
    sinr.sort()

    mcs = []
    bler = []
    errors = deque(maxlen=window)
    rows = read_table(folder / "DlRxPhyStats.txt", imsi)
    rows.sort(key=lambda row: float(row["time"]))
    for row in rows:
        if int(row["rv"]) != 0:
            continue
        t = float(row["time"]) / 1000
        mcs.append((t, int(row["mcs"])))
        errors.append(1 - int(row["correct"]))
        bler.append((t, 100 * sum(errors) / len(errors)))

    received = defaultdict(int)
    for row in read_table(folder / "DlRlcStats.txt", imsi):
        if int(row["LCID"]) > 2:
            start = float(row["start"])
            end = float(row["end"])
            received[start, end] += int(row["RxBytes"])

    rate = []
    for (start, end), size in sorted(received.items()):
        if end > start:
            rate.append((start, 8 * size / (end - start) / 1e6))
    if rate:
        rate.append((max(end for start, end in received), rate[-1][1]))
    if not sinr or not mcs or not rate:
        raise SystemExit(f"Недостаточно данных для построения: {folder}")
    return {"sinr": sinr, "mcs": mcs, "bler": bler, "rate": rate}


repo = Path(__file__).resolve().parent
search = repo / "tests/olla_search/20261221_005118_211169"
algorithms = {
    "olla": ("OLLA", repo / "tests/olla_manual/20261208_234843_642294/step_0.10", "step_NACK = 0.1", "#527eae"),
    "nolla": ("NOLLA", search / "NOLLA/value_0.07", "step_NACK = 0.07", "#3d9b88"),
    "nokia": ("Nokia OLLA", search / "Nokia/value_21", "Nokia_C_max = 21", "#ad6283"),
    "fast": ("Fast OLLA", search / "Fast_OLLA/value_2.64", "A_coef_target = 2.64", "#d58b39"),
}
algorithms["fast_olla"] = algorithms["fast"]
scenarios = {
    "from": "Удаление UE",
    "to": "Приближение UE",
    "static": "UE без движения",
    "staged": "Стабильный канал / удаление / провал / восстановление",
}

parser = argparse.ArgumentParser(description="Графики одного алгоритма OLLA по сохранённому прогону")
parser.add_argument("algorithm", type=str.lower, choices=algorithms)
parser.add_argument("scenario", choices=scenarios)
parser.add_argument("--run", type=int, default=2)
parser.add_argument("--folder", type=Path, help="Использовать другую папку прогона")
parser.add_argument("--imsi", type=int, default=1)
parser.add_argument("--window", type=int, default=128)
parser.add_argument("--output", type=Path)
parser.add_argument("--no-show", action="store_true")
args = parser.parse_args()
if args.window < 1:
    parser.error("Размер окна должен быть положительным")

name, base, parameter, color = algorithms[args.algorithm]
folder = args.folder or (base / f"run_{args.run}" / args.scenario)
data = read_run(folder, args.imsi, args.window)
output = args.output or (repo / "results/olla_plots" / args.algorithm / f"{args.scenario}_run_{args.run}.png")
title = f"{name} — {scenarios[args.scenario]}"
if args.folder is None:
    title += f" — {parameter}"

plt.rcParams.update({"font.size": 16, "axes.labelsize": 17, "legend.fontsize": 15})
fig, axes = plt.subplots(4, 1, figsize=(24, 15), sharex=True)
fig.subplots_adjust(left=0.08, right=0.98, bottom=0.07, top=0.87, hspace=0.23)
fig.suptitle(title, x=0.08, y=0.97, ha="left", fontsize=24, fontweight="bold")
fig.text(0.08, 0.93, f"UE {args.imsi} · первые передачи HARQ · окно BLER {args.window}", color="#666666")

axes[0].plot(*zip(*data["sinr"]), color="#46505b", linewidth=1.5)
axes[1].step(*zip(*data["mcs"]), where="post", color=color, linewidth=0.8)
axes[2].step(*zip(*data["bler"]), where="post", color=color, linewidth=0.8)
axes[3].step(*zip(*data["rate"]), where="post", color=color, linewidth=1.5)

axes[1].set(ylim=(-0.5, 28.5), yticks=range(0, 29, 4))
axes[2].axhline(10, color="#555555", linestyle="--", linewidth=1, label="Целевой BLER 10%")
axes[2].legend(loc="upper right")
axes[2].set_ylim(bottom=0)
axes[3].set_ylim(bottom=0)
labels = ["SINR, дБ", "MCS первых\nпередач", "BLER первых\nпередач, %", "DL RLC, Мбит/с"]
for axis, label in zip(axes, labels):
    axis.set_ylabel(label)
    axis.grid(alpha=0.25)
    axis.margins(x=0)
    if args.scenario == "staged":
        for t in [5, 10, 15]:
            axis.axvline(t, color="#888888", linestyle=":", linewidth=1)
        axis.axvspan(10, 15, color="#ad6283", alpha=0.08)
if args.scenario == "staged":
    for t, label in [(2.5, "Стабильный"), (7.5, "Удаление UE"),
                     (12.5, "Провал канала"), (17.5, "Восстановление")]:
        axes[0].text(t, 1.04, label, transform=axes[0].get_xaxis_transform(),
                     ha="center", fontsize=14)
axes[-1].set_xlabel("Время моделирования, с")

output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(output, dpi=160)
print(f"Данные: {folder.resolve()}")
print(f"График сохранён: {output.resolve()}")
if not args.no_show:
    plt.show()
