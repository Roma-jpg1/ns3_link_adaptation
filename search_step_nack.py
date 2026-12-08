import atexit
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path


repo = Path(__file__).resolve().parent
header = repo / "src/lte/model/simple-olla.h"
target_bler = 0.1
tolerance = 0.001
start_time = 4.0
speeds = [-30, 30, 0]
env = os.environ.copy()
env["NS_LOG"] = "PfFfMacScheduler=level_info|prefix_time"

program = (
    "lena-simple --useBlerAdaptation=1 "
    "--distance=500 --simTime=15s "
    "--ns3::LteUePhy::DownlinkCqiPeriodicity=80ms "
    "--ns3::LteHelper::PathlossModel=ns3::LogDistancePropagationLossModel "
    "--ns3::LogDistancePropagationLossModel::Exponent=3 "
    "--ns3::LogDistancePropagationLossModel::ReferenceLoss=38.97 "
    "--RngSeed=1"
)


def mean_bler(log_path):
    ack = 0
    nack = 0
    with log_path.open(encoding="utf-8", errors="replace") as log:
        for line in log:
            time = re.search(r"\+(\d+(?:\.\d+)?)s", line)
            if not time or float(time.group(1)) < start_time:
                continue
            if "SIMPLE_BLER ACK received" in line:
                ack += 1
            elif "SIMPLE_BLER NACK received" in line:
                nack += 1
    if ack + nack == 0:
        raise ValueError("Нет ответов HARQ")
    return nack / (ack + nack)


def run_step(step, folder, runs):
    new_value = f"double step_NACK = {step:.2f};"
    text = header.read_text()
    text = re.sub(r"double\s+step_NACK\s*=\s*[^;]+;", new_value, text)
    header.write_text(text)

    bler_values = []
    for rng_run in runs:
        for speed in speeds:
            direction = "to" if speed < 0 else "from" if speed > 0 else "static"
            run_folder = folder / f"step_{step:.2f}" / f"run_{rng_run}" / direction
            run_folder.mkdir(parents=True, exist_ok=False)
            scenario = f"{program} --speed={speed} --RngRun={rng_run}"
            command = [str(repo / "ns3"), "run", scenario, "--cwd", str(run_folder)]
            (run_folder / "command.txt").write_text(scenario + "\n", encoding="utf-8")
            log_path = run_folder / "run.log"
            with log_path.open("w", encoding="utf-8") as log:
                simulation = subprocess.run(
                    command, cwd=repo, env=env, stdout=log,
                    stderr=subprocess.STDOUT, text=True
                )
            if simulation.returncode != 0:
                print(f"Ошибка прогона. Лог: {log_path}", flush=True)
                simulation.check_returncode()
            bler = mean_bler(log_path)
            bler_values.append(bler)
            with (folder / "results.txt").open("a", encoding="utf-8") as results:
                results.write(
                    f"step_NACK={step:.2f} | RngRun={rng_run} | {direction} | "
                    f"speed={speed} м/с | BLER={bler:.6%}\n"
                )

    average = sum(bler_values) / len(bler_values)
    with (folder / "results.txt").open("a", encoding="utf-8") as results:
        results.write(f"step_NACK={step:.2f} | RngRun={runs} | mean={average:.6%}\n")
    print(f"Шаг {step:.2f}, BLER {average:.2%}", flush=True)
    return average


def restore_header(original):
    header.write_text(original)
    subprocess.run([str(repo / "ns3"), "build", "lena-simple"],
                   cwd=repo, stdout=subprocess.DEVNULL, check=True)


folder = repo / "tests" / "olla_manual" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
folder.mkdir(parents=True, exist_ok=False)
print(f"Результаты сохраняются в: {folder}", flush=True)

atexit.register(restore_header, header.read_text())

print("Поиск шага", flush=True)
bler_by_step = {}
coarse_steps = [1, 2, 5] + list(range(10, 301, 10))
for i in coarse_steps:
    bler_by_step[i] = run_step(i / 100, folder, [1])

best = min(bler_by_step, key=lambda i: abs(bler_by_step[i] - target_bler))
left = max(1, best - 10)
right = min(300, best + 10)
for i in range(left, right + 1):
    if i not in bler_by_step:
        bler_by_step[i] = run_step(i / 100, folder, [1])

candidates = sorted(bler_by_step, key=lambda i: abs(bler_by_step[i] - target_bler))[:3]
print("Повторная проверка трёх шагов", flush=True)
checked_bler = {}
for i in candidates:
    checked_bler[i] = run_step(i / 100, folder, [2, 3, 4])

best = min(checked_bler, key=lambda i: abs(checked_bler[i] - target_bler))
bler = checked_bler[best]
summary = f"Лучший шаг {best / 100:.2f}, BLER {bler:.6%}\n"
summary += f"Целевой BLER {target_bler:.0%}, допуск {tolerance * 100:g} п.п.\n"
if abs(bler - target_bler) > tolerance:
    summary += "Целевой BLER не достигнут в пределах допуска.\n"
(folder / "best_step.txt").write_text(summary, encoding="utf-8")
print(summary, end="")
