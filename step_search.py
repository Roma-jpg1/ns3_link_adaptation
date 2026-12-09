import atexit
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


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


def mean_bler(log):
    ack = 0
    nack = 0
    for line in log.splitlines():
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
            scenario = f"{program} --speed={speed} --RngRun={rng_run}"
            command = [str(repo / "ns3"), "run", scenario, "--cwd", folder]
            simulation = subprocess.run(
                command, cwd=repo, env=env, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True
            )
            if simulation.returncode != 0:
                print(simulation.stdout, end="")
                simulation.check_returncode()
            bler_values.append(mean_bler(simulation.stdout))

    average = sum(bler_values) / len(bler_values)
    print(f"Шаг {step:.2f}, BLER {average:.2%}", flush=True)
    return average


def restore_header(original):
    header.write_text(original)
    subprocess.run([str(repo / "ns3"), "build", "lena-simple"],
                   cwd=repo, stdout=subprocess.DEVNULL, check=True)


atexit.register(restore_header, header.read_text())

with TemporaryDirectory() as folder:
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
    print(f"Лучший шаг {best / 100:.2f}, BLER {bler:.2%}")
    if abs(bler - target_bler) > tolerance:
        print(f"Целевой BLER {target_bler:.0%} не достигнут в пределах допуска {tolerance * 100:g} п.п.")
