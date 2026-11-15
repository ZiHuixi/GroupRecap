"""Task console output exposes useful states without dumping data or tracebacks."""
import logging
import subprocess
import sys
from app.infra.jobs import Job
from app.infra.log import ConsoleFormatter


def test_progress_logging_throttles_updates_and_keeps_payload_private(caplog, monkeypatch):
    from app.infra import jobs
    logger = logging.getLogger('test-progress-output')
    monkeypatch.setattr(jobs, '_LOG', logger)
    ticks = [10.0]
    monkeypatch.setattr(jobs.time, 'monotonic', lambda: ticks[0])
    with caplog.at_level(logging.INFO, logger=logger.name):
        job = Job('abcdef123456')
        job.stage, job.message, job.progress = 'measure', '正在分析：常用词', .10
        job.push('progress', {'private': 'chat contents and api key'})
        for _ in range(10):
            job.push('progress', {'private': 'chat contents and api key'})
        assert len(caplog.records) == 1
        ticks[0] += 5
        job.push('progress', {})
        job.done, job.stage, job.seconds, job.progress = True, 'done', 12.5, 1
        job.push('done', {})
    assert len(caplog.records) == 3
    assert '常用词' in caplog.text and '100%' in caplog.text and '12.5' in caplog.text
    assert 'chat contents' not in caplog.text and 'api key' not in caplog.text


def test_console_hides_traceback_but_preserves_record_for_file():
    try:
        raise ValueError('sensitive diagnostic detail')
    except ValueError:
        record = logging.LogRecord('app.test', logging.ERROR, '', 1, '任务失败，请查看日志', (), sys.exc_info())
    assert 'sensitive' not in ConsoleFormatter('%(message)s').format(record)
    assert 'sensitive' in logging.Formatter('%(message)s').format(record)


def test_application_loggers_reach_console_and_rotating_file(tmp_path):
    code = '''
import logging,sys
from pathlib import Path
from app.infra.log import setup
setup(Path(sys.argv[1]))
logging.getLogger('app.measure.example').info('后台任务状态已更新')
'''
    result = subprocess.run([sys.executable, '-X', 'utf8', '-c', code, str(tmp_path)], capture_output=True, text=True, encoding='utf8')
    assert result.returncode == 0, result.stderr
    assert result.stdout.count('后台任务状态已更新') == 1
    assert '后台任务状态已更新' in (tmp_path / 'groupreport.log').read_text(encoding='utf8')
