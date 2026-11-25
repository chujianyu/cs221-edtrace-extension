"""Wall-clock supervision using fresh exec'd workers, never an inherited MLX runtime."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .local_repair import load_review_input, run_repair, _seeds
from .store import read_json, write_json


def supervised_repair(source, output, model_path, budget_seconds=300, findings_path=None, worker_command=None):
    started = time.monotonic()
    if not 0 < budget_seconds <= 300:
        raise ValueError('Repair wall budget must be positive and at most 300 seconds')
    source, output = Path(source).resolve(), Path(output).resolve()
    if source == output or source in output.parents:
        raise ValueError('Repair output must be separate from the source')
    if output.exists() and any(output.iterdir()):
        raise ValueError('Use a fresh repair output directory')
    original = load_review_input(source)
    _seeds(findings_path, original)
    output.parent.mkdir(parents=True, exist_ok=True)
    reserve = min(3.0, budget_seconds * 0.3)
    # Output-token and prefill-chunk checks are cooperative. Reserve time for
    # the current GPU chunk to finish and verified edits to be persisted.
    finalization_grace = min(20.0, budget_seconds * 0.2)
    worker_budget = max(0.001, budget_seconds - reserve - finalization_grace - (time.monotonic() - started))
    hard_timeout, exit_code, failure = False, None, None
    with tempfile.TemporaryDirectory(prefix='.' + output.name + '-worker-', dir=output.parent) as temp:
        worker_output = Path(temp) / 'result'
        log = Path(temp) / 'worker.log'
        command = worker_command or [sys.executable, '-m', 'explanations.local_repair',
            '--worker', '--source', str(source), '--out', str(worker_output),
            '--model-path', str(Path(model_path).resolve()), '--budget-seconds', str(worker_budget)]
        if findings_path and worker_command is None:
            command += ['--findings', str(Path(findings_path).resolve())]
        process_started = time.monotonic()
        with log.open('w') as stream:
            owns_group=not os.environ.get('EDTRACE_PIPELINE_WORKER')
            process = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT,
                cwd=Path(__file__).resolve().parents[1], start_new_session=owns_group)
            try:
                exit_code = process.wait(timeout=max(0.001, budget_seconds - reserve - (time.monotonic() - started)))
            except subprocess.TimeoutExpired:
                hard_timeout = True
                def stop(sig):
                    try:
                        if os.name == 'posix' and owns_group: os.killpg(process.pid, sig)
                        elif sig == signal.SIGTERM: process.terminate()
                        else: process.kill()
                    except ProcessLookupError:
                        pass
                stop(signal.SIGTERM)
                wait = min(0.5, reserve / 3)
                try:
                    process.wait(timeout=wait)
                except subprocess.TimeoutExpired:
                    stop(signal.SIGKILL)
                    try: process.wait(timeout=wait)
                    except subprocess.TimeoutExpired: failure = 'Worker termination not yet acknowledged by the OS'
                exit_code = process.poll()
        process_elapsed = time.monotonic() - process_started
        if not hard_timeout and exit_code == 0:
            try:
                candidate = load_review_input(worker_output)
                report = read_json(worker_output / 'review.json')
                if report['source_artifact_hash'] != original['artifact_hash']:
                    raise ValueError('Worker result belongs to another source')
                if candidate['inputs'] != original['inputs']:
                    raise ValueError('Worker changed frozen source inputs')
                shutil.copytree(worker_output, output, dirs_exist_ok=True)
            except (ValueError, KeyError, OSError) as exc:
                failure = str(exc)
        else:
            failure = failure or ('Worker wall-clock deadline reached' if hard_timeout else f'Worker exited with code {exit_code}')
        if failure:
            def unavailable(_deadline):
                raise TimeoutError(failure)
            report = run_repair(source, output, unavailable, budget_seconds, findings_path)
            if (worker_output / 'calls').exists():
                shutil.copytree(worker_output / 'calls', output / 'interrupted-worker-calls', dirs_exist_ok=True)
                receipts = [read_json(p) for p in (worker_output / 'calls').glob('*.json')]
                report['interrupted_worker_completed_tokens'] = {
                    k: sum(r.get(k, 0) for r in receipts) for k in ['input_tokens', 'output_tokens']}
            report['token_accounting_complete'] = False
        shutil.copyfile(log, output / 'worker.log')
    report['worker_reported_seconds'] = report['wall_seconds']
    report['worker_wall_seconds'] = process_elapsed
    report['wall_seconds'] = time.monotonic() - started
    report['budget_seconds'] = budget_seconds
    report['worker_finalization_grace_seconds'] = finalization_grace
    report['hard_timeout'] = hard_timeout
    report['supervision'] = 'Fresh Python process; terminate/kill before deadline with reserved finalization time'
    report['worker_exit_code'] = exit_code
    report['budget_overrun_seconds'] = max(0, report['wall_seconds'] - budget_seconds)
    write_json(output / 'review.json', report)
    write_json(output / 'run.json', report)
    return report
