import argparse
import math
import re
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt


LOG_RECORD = re.compile(r"\+(\d+(?:\.\d+)?)s.*?\b(SIMPLE_MCS|SIMPLE_BLER) (.*)")
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"


def read_args():
    parser = argparse.ArgumentParser(description="Графики SINR, MCS, BLER и спектральной эффективности")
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
    return args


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
            if columns and len(values) >= len(columns):
                row = dict(zip(columns, values))
                cell = row.get("cellId", row.get("CellId"))
                label = f"Сота {cell}, UE {row['IMSI']}"
                series[label].append((float(row["time"]), float(row[column])))
    if not series:
        raise SystemExit(f"В файле нет данных: {path}")
    return series


def read_log(path):
    base_mcs, bler, events = [], [], []
    if path.is_file():
        with path.open(encoding="utf-8", errors="replace") as file:
            for line in file:
                match = LOG_RECORD.search(line)
                if not match:
                    continue
                time, kind, message = match.groups()
                time = float(time)
                if message in ("ACK received", "NACK received"):
                    events.append((time, message.split()[0], None))
                    continue

                fields = dict(re.findall(r"(\w+)=(\S+)", message))
                if kind == "SIMPLE_MCS":
                    base = int(fields["base"])
                    base_mcs.append((time, base))
                    events.append((time, "MCS", (int(fields["cqi"]), base, int(fields["selected"]))))
                elif (samples := int(fields.get("samples", 0))) > 0:
                    bler.append((time, samples, 100 * float(fields["bler"])))
    return base_mcs, bler, events


def recover_efficiency(events):
    model = Path(__file__).resolve().parent / "src/lte/model"
    amc = (model / "lte-amc.cc").read_text(encoding="utf-8")
    header = (model / "simple-olla.h").read_text(encoding="utf-8")
    olla = (model / "simple-olla.cc").read_text(encoding="utf-8")

    def table(name):
        match = re.search(rf"\b{name}\[\d*\]\s*=\s*\{{([^}}]+)\}}", amc)
        if not match:
            raise ValueError(f"в lte-amc.cc нет таблицы {name}")
        values = re.sub(r"//[^\n]*|/\*.*?\*/", "", match[1], flags=re.S)
        return [float(value) for value in re.findall(NUMBER, values)]

    def setting(name):
        match = re.search(rf"\b{name}\s*=\s*({NUMBER})\s*;", header)
        if not match:
            raise ValueError(f"в simple-olla.h не найден параметр {name}")
        return float(match[1])

    cqi_eff = table("SpectralEfficiencyForCqi")
    mcs_eff = table("SpectralEfficiencyForMcs")[:29]  # 29–31 are reserved.
    mcs_by_cqi = [max(0, bisect_right(mcs_eff, value) - 1) for value in cqi_eff]
    thresholds = {value: current for value, previous, current
                  in zip(cqi_eff[1:], mcs_by_cqi, mcs_by_cqi[1:]) if current != previous}

    nack_step, target, offset = map(setting, ("step_NACK", "target_BLER", "offset"))
    if not 0 < target < 1:
        raise ValueError("target_BLER должен быть между 0 и 1")
    steps = {"ACK": target * nack_step / (1 - target), "NACK": nack_step}
    updates = {}
    for kind, step in steps.items():
        clamped = re.search(
            rf"std::clamp\(\s*offset\s*([+-])\s*step_{kind}\s*,\s*({NUMBER})\s*,\s*({NUMBER})\s*\)",
            olla,
        )
        if clamped:
            sign, low, high = clamped.groups()
            bounds = float(low), float(high)
        else:
            plain = re.search(rf"\boffset\s*([+-])=\s*step_{kind}\s*;", olla)
            if not plain:
                raise ValueError(f"в simple-olla.cc не найдено обновление offset для {kind}")
            sign, bounds = plain[1], (-math.inf, math.inf)
        updates[kind] = (step if sign == "+" else -step, *bounds)

    try:
        efficiency = replay_efficiency(events, cqi_eff, mcs_by_cqi, updates, offset)
    except ValueError as current_error:
        # Parameters used before the clamps were removed from the scheduler experiment.
        earlier = {"ACK": (-(0.1 * 0.1 / (1 - 0.1)), -3.0, 5.0), "NACK": (0.1, -3.0, 5.0)}
        if updates == earlier and offset == 0:
            raise
        try:
            efficiency = replay_efficiency(events, cqi_eff, mcs_by_cqi, earlier, 0.0)
        except ValueError:
            raise current_error from None
        print("Спектральная эффективность восстановлена по настройкам прежней OLLA с ограничением offset.")
    return efficiency, thresholds


def replay_efficiency(events, cqi_eff, mcs_by_cqi, updates, offset):
    efficiency = []
    last_time = -math.inf
    for time, kind, decision in events:
        if time < last_time:
            raise ValueError("в run.log перемешаны записи разных прогонов")
        last_time = time
        if kind in updates:
            step, low, high = updates[kind]
            offset = min(high, max(low, offset + step))
            continue

        cqi, base_mcs, selected_mcs = decision
        if not 0 <= cqi < len(cqi_eff):
            raise ValueError(f"некорректный CQI на {time:g} с")
        base = cqi_eff[cqi]
        corrected = max(0.0, base - offset) if cqi else base
        corrected_cqi = bisect_right(cqi_eff, corrected) - 1
        if mcs_by_cqi[cqi] != base_mcs or mcs_by_cqi[corrected_cqi] != selected_mcs:
            raise ValueError(f"MCS на {time:g} с не совпадает с текущей OLLA; проверь версию кода и лог")
        efficiency.append((time, base, corrected))
    return efficiency


def plot_series(axis, folder, traces, *, in_db=False):
    for name, direction, column in traces:
        for label, series in read_series(folder / name, column).items():
            points = sorted(series, key=lambda point: point[0])
            if in_db:
                points = [(t, 10 * math.log10(value)) for t, value in points if value > 0]
            if not points:
                continue
            times, values = zip(*points)
            if in_db:
                axis.plot(times, values, label=f"{label}, {direction}")
            else:
                axis.step(times, values, where="post", label=f"{label}, {direction}")


def style_axis(axis, title, unit):
    axis.set_ylabel(unit)
    axis.set_axisbelow(True)
    axis.spines[["top", "right"]].set_visible(False)
    axis.grid(color="#dce4ef", alpha=0.85)
    has_legend = bool(axis.get_legend_handles_labels()[1])
    if has_legend:
        axis.legend(loc="lower left", bbox_to_anchor=(0, 1), frameon=False, ncol=4, fontsize=9)
    axis.set_title(title, loc="left", fontweight="bold", pad=23 if has_legend else 6)


def plot_efficiency(axis, efficiency, thresholds):
    times, base, corrected = zip(*efficiency)
    axis.step(times, base, where="post", color="#3e4b59", linestyle="--", label="По CQI")
    axis.step(times, corrected, where="post", color="#175e98", label="После OLLA")
    axis.fill_between(times, base, list(map(max, base, corrected)), step="post",
                      color="#279477", alpha=0.22, label="OLLA повышает")
    axis.fill_between(times, base, list(map(min, base, corrected)), step="post",
                      color="#ce653a", alpha=0.35, label="OLLA понижает")
    lowered = [(time, after) for time, before, after in efficiency if after < before]
    if lowered:
        axis.scatter(*zip(*lowered), color="#ce653a", s=10, zorder=4)

    low, high = min(min(base), min(corrected)), max(max(base), max(corrected))
    low = max((value for value in thresholds if value < low), default=low)
    high = min((value for value in thresholds if value > high), default=high)
    visible = sorted((value, mcs) for value, mcs in thresholds.items() if low <= value <= high)
    for i, (value, mcs) in enumerate(visible):
        axis.axhline(value, linestyle=":", color="#6e7c8f", linewidth=0.85, zorder=1)
        axis.annotate(f"MCS {mcs}", (1, value), xycoords=axis.get_yaxis_transform(),
                      xytext=(4 + 30 * (i % 2), 0), textcoords="offset points",
                      fontsize=8, va="center", color="#4d596b", annotation_clip=False)
    padding = max(0.06, 0.05 * (high - low))
    axis.set_ylim(low - padding, high + padding)
    style_axis(axis, "Спектральная эффективность DL и пороги MCS", "бит/с/Гц")


def plot_bler(axis, bler, args):
    times, samples, values = zip(*bler)
    axis.step(times, values, where="post", color="#bd3838", label="BLER первых передач")
    for value, label in [(args.up_threshold, "Порог повышения MCS"),
                         (args.down_threshold, "Порог снижения MCS")]:
        if value is not None:
            axis.axhline(100 * value, linestyle="--", label=f"{label}: {100 * value:g}%")
    axis.set_ylim(bottom=-0.5)
    style_axis(axis, f"BLER DL: окно до {max(samples)} первых передач", "Ошибки, %")


def main():
    args = read_args()
    folder = args.folder.resolve()
    base_mcs, bler, events = read_log(folder / "run.log")
    efficiency, thresholds = [], {}
    if base_mcs:
        try:
            if not any(kind in ("ACK", "NACK") for _, kind, _ in events):
                raise ValueError("в run.log нет записей ACK/NACK")
            efficiency, thresholds = recover_efficiency(events)
        except (OSError, ValueError) as error:
            print(f"График спектральной эффективности пропущен: {error}")
    heights = [2.4, 2.4] + ([4.4] if efficiency else []) + ([2.4] if bler else [])
    fig, axes = plt.subplots(len(heights), 1, figsize=(12, sum(heights) + 1.2),
                             height_ratios=heights, sharex=True, layout="constrained")

    plot_series(axes[0], folder, [
        ("DlRsrpSinrStats.txt", "DL", "sinr"), ("UlSinrStats.txt", "UL", "sinrLinear")
    ], in_db=True)
    style_axis(axes[0], "SINR DL и UL", "дБ")

    plot_series(axes[1], folder, [("DlMacStats.txt", "DL", "mcsTb1"), ("UlMacStats.txt", "UL", "mcs")])
    if base_mcs:
        axes[1].step(*zip(*base_mcs), where="post", linestyle="--", color="#414d60",
                     label="DL: базовый MCS по CQI")
    axes[1].set(ylim=(-0.7, 28.7), yticks=range(0, 29, 4))
    style_axis(axes[1], "MCS DL и UL", "MCS")

    if efficiency:
        plot_efficiency(axes[2], efficiency, thresholds)
    if bler:
        plot_bler(axes[-1], bler, args)
    axes[-1].set_xlabel("Время, с")

    output = args.output or (folder / "sinr_mcs_bler.png" if args.no_show else None)
    if output is not None:
        output = output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output, dpi=160)
        print(f"График сохранён: {output}")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
