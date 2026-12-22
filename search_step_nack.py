import argparse
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path


repo = Path(__file__).resolve().parent
header = repo / "src/lte/model/simple-olla.h"
source = repo / "src/lte/model/simple-olla.cc"
original_header = header.read_text()
original_source = source.read_text()

target_bler = 0.1
tolerance = 0.001
start_time = 4.0
distance = 500
sim_time = 15
scenarios = [("from", 30), ("to", -30), ("static", 0)]
steps = [1, 2, 5] + list(range(10, 301, 10))
check_runs = [2, 3, 4]

algorithms = [
    ("OLLA", "step_NACK", 100, "--useBlerAdaptation=1"),
    ("NOLLA", "step_NACK", 100, "--ns3::PfFfMacScheduler::NollaAdaptation=true"),
    ("Nokia", "Nokia_C_max", 1, "--ns3::PfFfMacScheduler::NokiaAdaptation=true"),
    ("Fast_OLLA", "A_coef_target", 100, "--useFastOlla=1"),
]

parser = argparse.ArgumentParser(description="Поиск параметров четырёх OLLA по трём сценариям")
parser.add_argument("--quick", action="store_true", help="Короткая проверка работы скрипта")
args = parser.parse_args()
if args.quick:
    steps = [10]
    check_runs = [2]
    sim_time = 5

env = os.environ.copy()
env["NS_LOG"] = "PfFfMacScheduler=level_info|prefix_time"
folder = repo / "tests/olla_search" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
folder.mkdir(parents=True)

program = (
    f"lena-simple --distance={distance} --simTime={sim_time}s "
    "--useBlerAdaptation=0 --useFastOlla=0 "
    "--ns3::PfFfMacScheduler::NollaAdaptation=false "
    "--ns3::PfFfMacScheduler::NokiaAdaptation=false "
    "--ns3::LteUePhy::DownlinkCqiPeriodicity=80ms "
    "--ns3::LteHelper::PathlossModel=ns3::LogDistancePropagationLossModel "
    "--ns3::LogDistancePropagationLossModel::Exponent=3 "
    "--ns3::LogDistancePropagationLossModel::ReferenceLoss=38.97 "
    "--RngSeed=1"
)


def set_parameter(name, value):
    # Меняем только исследуемый параметр, остальные берём из исходного кода.
    header_text = original_header
    source_text = original_source
    if name == "A_coef_target":
        source_text, count = re.subn(
            r"double A_coef_dB = [^;]+;",
            f"double A_coef_dB = {value:.2f} + delta_dB;", source_text
        )
        if count != 2:
            raise ValueError("Не найдены два расчёта коэффициента Fast OLLA")
    else:
        header_text, count = re.subn(
            rf"\b{name}\s*=\s*[^;]+;", f"{name} = {value:g};", header_text
        )
        if count != 1:
            raise ValueError(f"Не найден параметр {name}")
        if name == "Nokia_C_max":
            header_text, count = re.subn(
                r"\bNokia_C_min\s*=\s*[^;]+;", f"Nokia_C_min = {-value:g};", header_text
            )
            if count != 1:
                raise ValueError("Не найден параметр Nokia_C_min")
    header.write_text(header_text)
    source.write_text(source_text)
    with (folder / "build.log").open("a") as log:
        subprocess.run([str(repo / "ns3"), "build", "lena-simple", "-j", "4"],
                       cwd=repo, stdout=log, stderr=subprocess.STDOUT, check=True)


def read_bler(log_path):
    # BLER считаем по отдельным ACK/NACK, а не по среднему скользящего окна.
    ack = 0
    nack = 0
    with log_path.open(encoding="utf-8", errors="replace") as log:
        for line in log:
            if "SIMPLE_BLER ACK received" not in line and "SIMPLE_BLER NACK received" not in line:
                continue
            timestamp = re.search(r"\+([\d.]+)s", line)
            if not timestamp or float(timestamp[1]) < start_time:
                continue
            if "ACK received" in line and "NACK received" not in line:
                ack += 1
            else:
                nack += 1
    if ack + nack == 0:
        raise ValueError(f"Нет ответов HARQ после {start_time} с: {log_path}")
    return ack, nack


def run_parameter(algorithm, parameter, scale, flags, step, runs):
    value = step / scale
    set_parameter(parameter, value)
    values = []
    print(f"{algorithm}: {parameter} = {value:g}, прогоны {runs}", flush=True)
    for run in runs:
        for direction, speed in scenarios:
            run_folder = folder / algorithm / f"value_{value:g}" / f"run_{run}" / direction
            run_folder.mkdir(parents=True)
            command = f"{program} {flags} --speed={speed} --RngRun={run}"
            (run_folder / "command.txt").write_text(command + "\n")
            with (run_folder / "run.log").open("w") as log:
                simulation = subprocess.Popen(
                    [str(repo / "ns3"), "run", "--no-build", command, "--cwd", str(run_folder)],
                    cwd=repo, env=env, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True
                )
                for line in simulation.stdout:
                    if "SIMPLE_" in line or "FAST_OLLA" in line or not line.startswith("+"):
                        log.write(line)
                code = simulation.wait()
            if code != 0:
                raise RuntimeError(f"Ошибка моделирования. Лог: {run_folder / 'run.log'}")
            ack, nack = read_bler(run_folder / "run.log")
            bler = nack / (ack + nack)
            values.append(bler)
            with (folder / "metrics.csv").open("a") as metrics:
                metrics.write(f"{algorithm},{parameter},{value:g},{run},{direction},{speed},"
                              f"{ack},{nack},{bler:.9f}\n")
            print(f"  {direction}: BLER = {bler:.4%}", flush=True)
    average = sum(values) / len(values)
    with (folder / "search.csv").open("a") as results:
        results.write(f"{algorithm},{parameter},{value:g},{'-'.join(map(str, runs))},{average:.9f}\n")
    print(f"  Средний BLER = {average:.4%}\n", flush=True)
    return average


(folder / "metrics.csv").write_text("algorithm,parameter,value,run,scenario,speed,ack,nack,bler\n")
(folder / "search.csv").write_text("algorithm,parameter,value,runs,mean_bler\n")
summary = []
print(f"Результаты: {folder}", flush=True)
print(f"Целевой BLER: {target_bler:.0%}, начало измерений: {start_time:g} с", flush=True)
if args.quick:
    print("Проверочный режим: это не полный поиск оптимальных параметров.", flush=True)

try:
    for algorithm, parameter, scale, flags in algorithms:
        print(f"\n{algorithm}: грубый поиск", flush=True)
        bler_by_step = {}
        for step in steps:
            bler_by_step[step] = run_parameter(algorithm, parameter, scale, flags, step, [1])

        best = min(bler_by_step, key=lambda step: abs(bler_by_step[step] - target_bler))
        if not args.quick:
            print(f"{algorithm}: уточнение около {best / scale:g}", flush=True)
            for step in range(max(1, best - 10), min(300, best + 10) + 1):
                if step not in bler_by_step:
                    bler_by_step[step] = run_parameter(algorithm, parameter, scale, flags, step, [1])

        candidates = sorted(bler_by_step, key=lambda step: abs(bler_by_step[step] - target_bler))[:3]
        checked = {}
        print(f"{algorithm}: повторная проверка кандидатов", flush=True)
        for step in candidates:
            checked[step] = run_parameter(algorithm, parameter, scale, flags, step, check_runs)

        best = min(checked, key=lambda step: abs(checked[step] - target_bler))
        bler = checked[best]
        line = f"{algorithm}: {parameter} = {best / scale:g}, BLER = {bler:.6%}"
        if abs(bler - target_bler) > tolerance:
            line += " — вне допуска"
        summary.append(line)
        (folder / "best_parameters.txt").write_text("\n".join(summary) + "\n")
        print(line, flush=True)
finally:
    header.write_text(original_header)
    source.write_text(original_source)
    with (folder / "build.log").open("a") as log:
        subprocess.run([str(repo / "ns3"), "build", "lena-simple", "-j", "4"],
                       cwd=repo, stdout=log, stderr=subprocess.STDOUT, check=True)

print("\nЛучшие параметры в исследованном диапазоне:")
print("\n".join(summary))
print(f"Допуск BLER: {tolerance * 100:g} п.п.")
print(f"Метрики и параметры сохранены: {folder}")
